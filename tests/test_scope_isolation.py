"""Scope and read rules outside a request: client_key replays across
scopes, chat subject cards, recipients of a delayed notice, host hook
refusals in a host's own door, and the lifecycle withdrawal warning."""
import pytest

from stapel_posts.functions import subject_cards
from stapel_posts.models import ContentStatus, Post

from .factories import make_post
from .fakes import SpaceScope
from .helpers import V1, key
from .test_tracking import TICKET, TICKET_LIFECYCLE, _user

pytestmark = pytest.mark.django_db


@pytest.fixture
def two_scopes(settings, space):
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "KINDS": {"ticket": {**TICKET, "author_unpublish": "initial", "author_delete": "initial"},
                  "memo": {"audience": True}},
        "LIFECYCLES": {"ticket": TICKET_LIFECYCLE},
        "AUDIENCE_RECIPIENTS": "test.unused",
        "DISCUSSION_FUNCTION": "",
    }
    member, agent, outsider = _user("member"), _user("agent"), _user("outsider")
    space.add(member)
    space.add(agent, "ticket.process")
    return member, agent, outsider


class TestClientKeyReplay:
    def test_a_key_from_another_scope_is_409_without_data(self, two_scopes, client_for):
        member = two_scopes[0]
        elsewhere = make_post(member, scope_key="ws-2", title="Other tenant", client_key="k-1",
                              status=ContentStatus.PUBLISHED)
        r = client_for(member).post(f"{V1}/posts/", {"kind": "post", "body": "hi", "client_key": "k-1"},
                                    format="json")
        assert r.status_code == 409 and key(r) == "error.409.posts_client_key_reused"
        body = r.content.decode()
        assert "Other tenant" not in body and not r.json().get("params") and '"id"' not in body
        assert elsewhere.scope_key == "ws-2"
        assert Post.objects.filter(client_key="k-1").count() == 1

    def test_a_deleted_post_elsewhere_is_409_too(self, two_scopes, client_for):
        member = two_scopes[0]
        make_post(member, scope_key="ws-2", client_key="k-2", status=ContentStatus.DELETED)
        r = client_for(member).post(f"{V1}/posts/", {"kind": "post", "body": "hi", "client_key": "k-2"},
                                    format="json")
        assert r.status_code == 409 and key(r) == "error.409.posts_client_key_reused"

    def test_same_scope_replay_still_returns_the_post(self, two_scopes, client_for):
        member = two_scopes[0]
        first = client_for(member).post(f"{V1}/posts/", {"kind": "post", "body": "hi", "client_key": "k-3"},
                                        format="json")
        again = client_for(member).post(f"{V1}/posts/", {"kind": "post", "body": "x", "client_key": "k-3"},
                                        format="json")
        assert (first.status_code, again.status_code) == (201, 200)
        assert again.json()["id"] == first.json()["id"] and again.json()["replayed"] is True


class TestSubjectCards:
    def _cards(self, payload):
        return subject_cards(payload)["cards"]

    def test_scope_is_respected_when_sent(self, two_scopes):
        member = two_scopes[0]
        here = make_post(member, title="Here", status=ContentStatus.PUBLISHED)
        there = make_post(member, scope_key="ws-2", title="There", status=ContentStatus.PUBLISHED)
        keys = [str(here.pk), str(there.pk)]
        cards = self._cards({"keys": keys, "scope_key": "ws-1"})
        assert cards[str(here.pk)]["title"] == "Here" and cards[str(there.pk)]["gone"] is True
        assert self._cards({"keys": keys, "scope_key": ""})[str(here.pk)]["gone"] is True

    def test_absent_fields_hide_private_and_addressed_posts(self, two_scopes):
        """A chat that sends only ``{keys}`` keeps its headers for every
        published post every member of its scope may read, any scope; a post
        of a ``read: author`` kind and an addressed post are gone without a
        viewer (fail-closed)."""
        member = two_scopes[0]
        here = make_post(member, title="Here", status=ContentStatus.PUBLISHED)
        there = make_post(member, scope_key="ws-2", title="There", status=ContentStatus.PUBLISHED)
        ticket = make_post(member, kind="ticket", title="T", state="new", status=ContentStatus.PUBLISHED)
        memo = make_post(member, kind="memo", title="M", audience=["zone:a"], status=ContentStatus.PUBLISHED)
        draft = make_post(member, title="D", status=ContentStatus.DRAFT)
        cards = self._cards({"keys": [str(p.pk) for p in (here, there, ticket, memo, draft)]})
        assert [cards[str(p.pk)]["gone"] for p in (here, there, ticket, memo, draft)] == [
            False, False, True, True, True]
        # The inversion: the same memo addressed to nobody keeps its card.
        Post.objects.filter(pk=memo.pk).update(audience=[])
        assert self._cards({"keys": [str(memo.pk)]})[str(memo.pk)]["title"] == "M"

    def test_one_request_per_call(self, two_scopes, settings):
        from django.utils.module_loading import import_string

        member = two_scopes[0]
        path = "stapel_posts.tests.test_scope_isolation.CountingScope"
        counting = import_string(path)  # the class the settings load, not this module's twin
        counting.reads = 0
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "SCOPE_PROVIDER": path}
        posts = [make_post(member, title=f"P{i}", status=ContentStatus.PUBLISHED) for i in range(5)]
        cards = self._cards({"keys": [str(p.pk) for p in posts], "scope_key": "ws-1",
                             "viewer_id": str(member.pk)})
        assert not any(c["gone"] for c in cards.values())
        assert counting.reads == 1

    def test_a_read_check_that_cannot_find_out_fails_the_call(self, two_scopes, settings):
        from stapel_core.django.api.permissions import MandateUnavailable

        member = two_scopes[0]
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS,
                                 "SCOPE_PROVIDER": "stapel_posts.tests.test_scope_isolation.DownScope"}
        post = make_post(member, title="P", status=ContentStatus.PUBLISHED)
        with pytest.raises(MandateUnavailable):
            subject_cards({"keys": [str(post.pk)], "viewer_id": str(member.pk)})
        # Without a viewer nothing is asked of the provider.
        assert self._cards({"keys": [str(post.pk)]})[str(post.pk)]["title"] == "P"

    def test_an_audience_resolver_that_is_down_fails_the_call(self, two_scopes, settings):
        from stapel_posts.services import PostsError

        member, agent, outsider = two_scopes
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "AUDIENCE_RESOLVER": "test.not_installed"}
        memo = make_post(member, kind="memo", title="M", audience=["zone:a"], status=ContentStatus.PUBLISHED)
        with pytest.raises(PostsError) as info:
            subject_cards({"keys": [str(memo.pk)], "viewer_id": str(agent.pk)})
        assert info.value.status == 503

    def test_viewer_who_cannot_read_gets_nothing(self, two_scopes):
        member, agent, outsider = two_scopes
        post = make_post(member, title="Members only", status=ContentStatus.PUBLISHED)
        ask = {"keys": [str(post.pk)], "scope_key": "ws-1"}
        assert self._cards({**ask, "viewer_id": str(member.pk)})[str(post.pk)]["title"] == "Members only"
        assert self._cards({**ask, "viewer_id": str(outsider.pk)})[str(post.pk)] == {
            "id": str(post.pk), "gone": True}
        assert self._cards({**ask, "viewer_id": "999999"})[str(post.pk)]["gone"] is True

    def test_author_only_kind(self, two_scopes, space):
        member, agent, outsider = two_scopes
        other = _user("other")
        space.add(other)
        ticket = make_post(member, kind="ticket", title="Leak", state="new", status=ContentStatus.PUBLISHED)
        ask = {"keys": [str(ticket.pk)], "scope_key": "ws-1"}
        assert self._cards({**ask, "viewer_id": str(other.pk)})[str(ticket.pk)]["gone"] is True
        assert self._cards({**ask, "viewer_id": str(member.pk)})[str(ticket.pk)]["title"] == "Leak"
        assert self._cards({**ask, "viewer_id": str(agent.pk)})[str(ticket.pk)]["title"] == "Leak"

    def test_addressed_post(self, two_scopes, settings):
        member, agent, outsider = two_scopes
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "AUDIENCE_RESOLVER": ""}
        memo = make_post(member, kind="memo", title="To zone", audience=["zone:a"],
                         status=ContentStatus.PUBLISHED)
        ask = {"keys": [str(memo.pk)], "scope_key": "ws-1"}
        # The author reads their own addressed post; a member outside the audience does not.
        assert self._cards({**ask, "viewer_id": str(member.pk)})[str(memo.pk)]["title"] == "To zone"
        assert self._cards({**ask, "viewer_id": str(agent.pk)})[str(memo.pk)]["gone"] is True

    def test_the_schema_admits_the_new_fields(self, two_scopes):
        from stapel_core.comm import call

        member = two_scopes[0]
        post = make_post(member, title="Via bus", status=ContentStatus.PUBLISHED)
        reply = call("posts.subject_cards", {"keys": [str(post.pk)], "scope_key": "ws-1",
                                             "viewer_id": str(member.pk)})
        assert reply["cards"][str(post.pk)]["title"] == "Via bus"


class TestReadersAmong:
    def test_filters_by_scope_read_policy_and_account(self, two_scopes, space):
        from django.contrib.auth import get_user_model

        from stapel_posts.services.access import readers_among

        member, agent, outsider = two_scopes
        other = _user("other")
        retired = _user("retired")
        space.add(other)
        space.add(retired)
        get_user_model().objects.filter(pk=retired.pk).update(is_active=False)
        everyone = [str(u.pk) for u in (outsider, other, retired, agent, member)] + ["nope", "", None]

        plain = make_post(member, status=ContentStatus.PUBLISHED)
        assert readers_among(plain, everyone) == [str(other.pk), str(agent.pk), str(member.pk)]

        ticket = make_post(member, kind="ticket", state="new", status=ContentStatus.PUBLISHED)
        assert readers_among(ticket, everyone) == [str(agent.pk), str(member.pk)]

        # Lost membership since the fact: no longer a reader.
        space.members.discard(str(other.pk))
        assert readers_among(plain, [str(other.pk)]) == []

        deleted = make_post(member, status=ContentStatus.DELETED)
        assert readers_among(deleted, everyone) == []

    def test_draft_reaches_only_its_author(self, two_scopes):
        from stapel_posts.services.access import readers_among

        member, agent, outsider = two_scopes
        draft = make_post(member, status=ContentStatus.DRAFT)
        assert readers_among(draft, [str(agent.pk), str(member.pk)]) == [str(member.pk)]


class TestHookRefused:
    def test_is_a_posts_error(self):
        from stapel_posts.hooks import HookRefused
        from stapel_posts.services import PostsError

        exc = HookRefused("error.409.host_taken", status=409, params={"unit": "1"})
        assert isinstance(exc, PostsError)
        assert (exc.status, exc.key, exc.error_key, exc.params) == (
            409, "error.409.host_taken", "error.409.host_taken", {"unit": "1"})
        assert HookRefused("error.400.host_x", status=500).status == 400

    def test_a_host_door_catches_it_as_posts_error(self, two_scopes, settings, rf):
        from stapel_posts.services import PostsError
        from stapel_posts.services.posts import create_post

        settings.STAPEL_POSTS = {
            **settings.STAPEL_POSTS,
            "KINDS": {**settings.STAPEL_POSTS["KINDS"],
                      "req": {"extra": "required", "create_hook": "stapel_posts.tests.test_scope_isolation.refuse"}},
        }
        request = rf.post("/")
        request.user = two_scopes[0]
        with pytest.raises(PostsError) as info:
            create_post(request, kind="req", body="b", extra={"x": 1})
        assert info.value.status == 409 and info.value.key == "error.409.host_taken"
        assert not Post.objects.filter(kind="req").exists()


class CountingScope(SpaceScope):
    reads = 0

    def can_read(self, request, scope_key):
        type(self).reads += 1
        return super().can_read(request, scope_key)


class DownScope(SpaceScope):
    def can_read(self, request, scope_key):
        from stapel_core.django.api.permissions import MandateUnavailable

        raise MandateUnavailable()


def refuse(*, post, kind, extra, request):
    from stapel_posts.hooks import HookRefused

    raise HookRefused("error.409.host_taken", status=409)


class TestWithdrawalWarning:
    def test_lifecycle_kind_left_at_always_warns(self, settings):
        from stapel_posts import checks as c

        settings.STAPEL_POSTS = {
            "KINDS": {"ticket": TICKET,
                      "explicit": {**TICKET, "author_unpublish": "always", "author_delete": "never"},
                      "half": {**TICKET, "author_unpublish": "initial"},
                      "blank": {**TICKET, "author_unpublish": "", "author_delete": None},
                      "plain": {"title": "optional"}},
            "LIFECYCLES": {"ticket": TICKET_LIFECYCLE},
        }
        findings = c.check_author_withdrawal(None)
        assert {f.id for f in findings} == {"stapel_posts.W005"}
        by_kind = {f.msg.split("'")[3]: f.msg for f in findings}
        assert set(by_kind) == {"ticket", "half", "blank"}
        assert "author_unpublish, author_delete" in by_kind["ticket"]
        assert "author_unpublish, author_delete" in by_kind["blank"]
        assert "author_delete" in by_kind["half"] and "author_unpublish" not in by_kind["half"]
