"""What a response offers is what the server accepts.

Walks every lifecycle move, publication move and assignment across actors
and statuses: an offered move is accepted (with its declared note policy),
a move not offered is refused. Also the server-computed attention bucket,
``stops_due`` on states, the assignee picker and the replay flag.
"""
import datetime

import pytest
from django.utils import timezone

from stapel_posts.models import ContentStatus, Post

from .factories import make_post
from .fakes import SpaceScope
from .helpers import V1, key
from .test_tracking import TICKET, TICKET_LIFECYCLE, _user

pytestmark = pytest.mark.django_db

REFUSED = (403, 404, 409)


@pytest.fixture
def desk(settings, space):
    """The helpdesk of ``test_tracking``: one ticket kind, a provider that
    answers about other members."""
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope",
        "KINDS": {"ticket": TICKET},
        "LIFECYCLES": {"ticket": TICKET_LIFECYCLE},
        "DISCUSSION_FUNCTION": "",
    }
    return space


@pytest.fixture
def cast(desk):
    author, agent, other, outsider = (_user(n) for n in ("author", "agent", "other", "outsider"))
    desk.add(author)
    desk.add(other)
    desk.add(agent, "ticket.process")
    return author, agent, other, outsider
STATES = list(TICKET_LIFECYCLE["states"])


def _guest_processor(space):
    from django.contrib.auth import get_user_model

    guest = get_user_model().objects.create_user(username="guest-proc", email="g@example.com", password="x",
                                                 is_anonymous=True)
    space.add(guest, "ticket.process")
    return guest


def _offered(client, pid, field):
    r = client.get(f"{V1}/posts/{pid}/")
    if r.status_code == 404:
        return None
    assert r.status_code == 200, r.content
    return r.json()[field]


class TestLifecycleWalk:
    @pytest.mark.parametrize("status", [ContentStatus.PUBLISHED, ContentStatus.UNPUBLISHED,
                                        ContentStatus.BLOCKED])
    def test_offered_equals_accepted(self, cast, desk, client_for, status):
        author, agent, other, outsider = cast
        actors = {"author": author, "agent": agent, "other": other, "outsider": outsider,
                  "guest": _guest_processor(desk)}
        offered_somewhere = set()
        for state in STATES:
            for name, actor in actors.items():
                client = client_for(actor)
                for target in STATES:
                    if target == state:
                        continue
                    post = make_post(author, kind="ticket", state=state, status=status, category="lights")
                    offered = _offered(client, post.pk, "transitions")
                    moves = {t["name"]: t for t in offered or []}
                    url = f"{V1}/posts/{post.pk}/transition/"
                    if target not in moves:
                        r = client.post(url, {"to_state": target, "note": "why"}, format="json")
                        assert r.status_code in REFUSED, (state, name, target, r.status_code)
                        continue
                    offered_somewhere.add((state, name, target, moves[target]["note"]))
                    assert status == ContentStatus.PUBLISHED and name not in ("outsider", "guest")
                    if moves[target]["note"] == "required":
                        r = client.post(url, {"to_state": target}, format="json")
                        assert r.status_code == 400 and key(r) == "error.400.posts_note_required"
                    r = client.post(url, {"to_state": target, "note": "why"}, format="json")
                    assert r.status_code == 200, (state, name, target, r.content)
                    assert Post.objects.get(pk=post.pk).state == target
        if status == ContentStatus.PUBLISHED:
            assert ("done", "author", "in_progress", "required") in offered_somewhere
            assert ("new", "agent", "rejected", "required") in offered_somewhere
            assert ("new", "agent", "accepted", "optional") in offered_somewhere
            assert ("done", "author", "closed", "optional") in offered_somewhere
        else:
            assert offered_somewhere == set()

    def test_transition_entries_carry_state_flags(self, cast, client_for):
        author, agent, _, _ = cast
        post = make_post(author, kind="ticket", state="in_progress", status="published", category="lights")
        moves = client_for(agent).get(f"{V1}/posts/{post.pk}/").json()["transitions"]
        assert moves == [
            {"name": "escalated", "label": "t.escalated", "terminal": False, "stops_due": False,
             "finished": False, "note": "optional"},
            {"name": "done", "label": "t.done", "terminal": False, "stops_due": True, "finished": False,
             "note": "optional"},
        ]


BOARD = {"write_capability": "notice.write", "publish_capability": "notice.publish",
         "moderate_capability": "notice.moderate", "premoderation": True, "drafts": True,
         "title": "required", "discussion": False}
PUB_STATUSES = [ContentStatus.DRAFT, ContentStatus.PENDING_MODERATION, ContentStatus.PUBLISHED,
                ContentStatus.UNPUBLISHED]


@pytest.fixture
def board(settings, space):
    settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": {"notice": BOARD}, "DISCUSSION_FUNCTION": ""}
    chief, editor, moderator, reader, outsider = (
        _user(n) for n in ("chief", "editor", "moderator", "reader", "outsider"))
    space.add(chief, "notice.write", "notice.publish")
    space.add(editor, "notice.write")
    space.add(moderator, "notice.moderate")
    space.add(reader)
    from django.contrib.auth import get_user_model

    guest = get_user_model().objects.create_user(username="guest-pub", email="gp@example.com", password="x",
                                                 is_anonymous=True)
    space.add(guest, "notice.write", "notice.publish")
    return {"chief": chief, "editor": editor, "moderator": moderator, "reader": reader,
            "outsider": outsider, "guest": guest}


class TestPublicationWalk:
    def test_offered_equals_accepted(self, board, client_for):
        accepted = set()
        for author_name in ("chief", "editor"):
            for status in PUB_STATUSES + [ContentStatus.BLOCKED]:
                for name, actor in board.items():
                    client = client_for(actor)
                    for target in PUB_STATUSES:
                        if target == status:
                            continue
                        post = make_post(board[author_name], kind="notice", title="Notice", status=status)
                        offered = _offered(client, post.pk, "statuses") or []
                        r = client.post(f"{V1}/posts/{post.pk}/publication/", {"to_status": target},
                                        format="json")
                        if target in offered:
                            assert r.status_code == 200, (author_name, status, name, target, r.content)
                            assert Post.objects.get(pk=post.pk).status == target
                            accepted.add((author_name, status, name, target))
                        else:
                            assert r.status_code in REFUSED, (author_name, status, name, target, r.status_code)
        assert ("editor", "draft", "editor", "pending_moderation") in accepted
        assert ("editor", "pending_moderation", "chief", "published") in accepted
        assert ("chief", "draft", "chief", "published") in accepted
        assert not any(name in ("reader", "outsider", "guest") for *_, name, _ in accepted)


class TestAssignableWalk:
    def test_flag_equals_acceptance(self, cast, desk, client_for):
        author, agent, other, outsider = cast
        actors = {"author": author, "agent": agent, "other": other, "outsider": outsider,
                  "guest": _guest_processor(desk)}
        for status in (ContentStatus.PUBLISHED, ContentStatus.UNPUBLISHED, ContentStatus.BLOCKED):
            for name, actor in actors.items():
                client = client_for(actor)
                post = make_post(author, kind="ticket", state="new", status=status, category="lights")
                flag = _offered(client, post.pk, "assignable")
                r = client.post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(agent.pk)}, format="json")
                if flag:
                    assert r.status_code == 200, (status, name, r.content)
                else:
                    assert r.status_code in REFUSED, (status, name, r.status_code)
                assert bool(flag) == (status == ContentStatus.PUBLISHED and name == "agent")

    def test_unpublished_post_is_not_assignable(self, cast, client_for):
        author, agent, _, _ = cast
        post = make_post(author, kind="ticket", state="new", status="unpublished", category="lights")
        r = client_for(agent).post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(agent.pk)},
                                   format="json")
        assert r.status_code in (404, 409)


class TestAttention:
    def test_wire_bucket_equals_the_ordering_rank(self, cast, client_for):
        from stapel_posts.services.posts import ATTENTION_BUCKETS, attention_rank

        author, agent, _, _ = cast
        now = timezone.now()
        dues = (None, now - datetime.timedelta(hours=5), now + datetime.timedelta(hours=5))
        for state in STATES:
            for due in dues:
                for assignee in ("", str(agent.pk)):
                    make_post(author, kind="ticket", state=state, status="published", category="lights",
                              due_at=due, assignee_id=assignee)
        ranks = dict(Post.objects.annotate(r=attention_rank(timezone.now())).values_list("pk", "r"))
        seen = {}
        url = f"{V1}/posts/?ordering=attention&limit=100"
        items = client_for(agent).get(url).json()["items"]
        assert len(items) == len(ranks)
        for item in items:
            assert item["attention"] == ATTENTION_BUCKETS[ranks[item["id"]]], item
            seen[item["attention"]] = True
        assert set(seen) == set(ATTENTION_BUCKETS)
        assert [ATTENTION_BUCKETS.index(i["attention"]) for i in items] == sorted(
            ATTENTION_BUCKETS.index(i["attention"]) for i in items)

    def test_no_lifecycle_has_no_bucket(self, space, user, client_for):
        space.add(user)
        post = make_post(user)
        assert client_for(user).get(f"{V1}/posts/{post.pk}/").json()["attention"] is None


class RecordingScope(SpaceScope):
    """Records what the picker asks. Imported by dotted path, so the test
    reads the class it loads the same way (``_recording``)."""

    asked: list = []

    def member_holds(self, scope_key, user_id, capability):
        from stapel_posts.tests.fakes import Space as Shared

        return scope_key == "ws-1" and (str(user_id), capability) in Shared.capabilities

    def members_holding(self, scope_key, capability, limit):
        from stapel_posts.tests.fakes import Space as Shared

        type(self).asked.append((scope_key, capability, limit))
        return sorted(u for u, cap in Shared.capabilities if cap == capability)[:limit]


RECORDING = "stapel_posts.tests.test_offered_actions.RecordingScope"


def _recording():
    from django.utils.module_loading import import_string

    return import_string(RECORDING)


class TestAssigneePicker:
    def _ticket(self, author, **extra):
        return make_post(author, kind="ticket", state="new", status="published", category="lights", **extra)

    def test_candidates_are_assignee_capability_holders(self, cast, client_for, cards):
        author, agent, other, _ = cast
        cards.names[str(agent.pk)] = "Agent"
        post = self._ticket(author)
        r = client_for(agent).get(f"{V1}/posts/{post.pk}/assignees/")
        assert r.status_code == 200, r.content
        assert r.json() == {"items": [{"user_id": str(agent.pk), "display_name": "Agent", "avatar": None}],
                            "has_more": False}
        for item in r.json()["items"]:
            ok = client_for(agent).post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": item["user_id"]},
                                        format="json")
            assert ok.status_code == 200

    def test_limit_and_has_more(self, cast, desk, client_for):
        author, agent, _, _ = cast
        for n in range(3):
            desk.add(_user(f"agent-{n}"), "ticket.process")
        post = self._ticket(author)
        body = client_for(agent).get(f"{V1}/posts/{post.pk}/assignees/?limit=2").json()
        assert len(body["items"]) == 2 and body["has_more"] is True
        body = client_for(agent).get(f"{V1}/posts/{post.pk}/assignees/?limit=500").json()
        assert len(body["items"]) == 4 and body["has_more"] is False

    def test_permissions_and_isolation(self, cast, client_for, settings):
        author, agent, other, outsider = cast
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "SCOPE_PROVIDER": RECORDING}
        recording = _recording()
        recording.asked = []
        post = self._ticket(author)
        url = f"{V1}/posts/{post.pk}/assignees/"
        r = client_for(author).get(url)
        assert r.status_code == 403 and key(r) == "error.403.posts_forbidden"
        assert client_for(other).get(url).status_code == 404
        assert client_for(outsider).get(url).status_code == 404
        foreign = make_post(author, kind="ticket", scope_key="ws-2", state="new", status="published")
        assert client_for(agent).get(f"{V1}/posts/{foreign.pk}/assignees/").status_code == 404
        hidden = self._ticket(author, title="")
        hidden.status = ContentStatus.UNPUBLISHED
        hidden.save(update_fields=["status"])
        r = client_for(agent).get(f"{V1}/posts/{hidden.pk}/assignees/")
        assert r.status_code == 404
        assert client_for(agent).get(url).status_code == 200
        assert recording.asked == [("ws-1", "ticket.process", 51)]

    def test_not_published_is_409_for_a_publisher(self, cast, client_for, settings):
        author, agent, _, _ = cast
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": {"ticket": {
            **TICKET, "publish_capability": "ticket.process"}}}
        post = make_post(author, kind="ticket", state="new", status="unpublished", category="lights")
        r = client_for(agent).get(f"{V1}/posts/{post.pk}/assignees/")
        assert r.status_code == 409 and key(r) == "error.409.posts_not_assignable"
        r = client_for(agent).post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(agent.pk)},
                                   format="json")
        assert r.status_code == 409 and key(r) == "error.409.posts_not_assignable"

    def test_kind_without_lifecycle(self, cast, client_for):
        author, agent, _, _ = cast
        post = make_post(author, scope_key="ws-1")
        r = client_for(agent).get(f"{V1}/posts/{post.pk}/assignees/")
        assert r.status_code == 400 and key(r) == "error.400.posts_no_lifecycle"

    def test_provider_without_members_holding_is_503(self, cast, client_for, settings):
        author, agent, _, _ = cast
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "SCOPE_PROVIDER": "stapel_posts.tests.fakes.SpaceScope"}
        post = self._ticket(author)
        r = client_for(agent).get(f"{V1}/posts/{post.pk}/assignees/")
        assert r.status_code == 503 and key(r) == "error.503.posts_assignees_unavailable"

    def test_default_provider_lists_active_accounts(self, db):
        from stapel_posts.scope import DefaultScopeProvider

        users = [_user(f"u{n}") for n in range(3)]
        users[1].is_active = False
        users[1].save(update_fields=["is_active"])
        provider = DefaultScopeProvider()
        ids = provider.members_holding("", "any", 10)
        assert str(users[1].pk) not in ids and {str(users[0].pk), str(users[2].pk)} <= set(ids)
        assert all(provider.member_holds("", u, "any") for u in ids)
        assert len(provider.members_holding("", "any", 1)) == 1


class TestKindsAndReplay:
    def test_kind_states_carry_stops_due_and_terminal(self, cast, client_for):
        author, _, _, _ = cast
        kinds = {k["name"]: k for k in client_for(author).get(f"{V1}/posts/kinds/").json()}
        states = {s["name"]: s for s in kinds["ticket"]["lifecycle"]["states"]}
        assert states["done"]["stops_due"] is True and states["done"]["terminal"] is False
        assert states["closed"]["stops_due"] is True and states["closed"]["terminal"] is True
        assert states["new"]["stops_due"] is False
        assert kinds["ticket"]["title"] == "optional"

    def test_replay_is_in_the_body(self, cast, client_for):
        author, _, _, _ = cast
        payload = {"kind": "ticket", "body": "Lamp", "category": "lights", "client_key": "k-9"}
        first = client_for(author).post(f"{V1}/posts/", payload, format="json")
        again = client_for(author).post(f"{V1}/posts/", payload, format="json")
        assert first.status_code == 201 and first.json()["replayed"] is False
        assert again.status_code == 200 and again.json()["replayed"] is True
        assert again.json()["id"] == first.json()["id"]
        listed = client_for(author).get(f"{V1}/posts/?kind=ticket").json()["items"][0]
        assert "replayed" not in listed

    def test_schema_types_the_policies(self):
        import json
        from pathlib import Path

        schema = json.loads((Path(__file__).resolve().parent.parent / "docs" / "schema.json").read_text())
        comps = schema["components"]["schemas"]
        assert comps["KindResponse"]["properties"]["title"]["$ref"].endswith("/PresencePolicyEnum")
        assert comps["Transition"]["properties"]["note"]["allOf"][0]["$ref"].endswith("/NotePolicyEnum")
        assert set(comps["AttentionBucketEnum"]["enum"]) == {"overdue", "waiting", "open", "paused", "closed"}
        assert "stops_due" in comps["State"]["required"]
        assert "replayed" in comps["PostCreateResponse"]["required"]
        assert "/posts/api/v1/posts/{post_id}/assignees/" in schema["paths"]


class LegacyPostPresenter:
    """A host presenter written against 0.2.0: ``present(post, request)``."""

    def present(self, post, request):
        from stapel_posts.presenters import PostPresenter

        return PostPresenter().present_many([post], request)[0]

    def present_many(self, posts, request):
        from stapel_posts.presenters import PostPresenter

        return PostPresenter().present_many(posts, request)


class TestSwappedPresenterCompat:
    def test_a_020_post_presenter_still_creates(self, cast, client_for, settings):
        from stapel_core.django import swappable

        from stapel_posts.presenters import POST_PRESENTER_KEY

        author, _, _, _ = cast
        settings.STAPEL_SWAP = {POST_PRESENTER_KEY: "stapel_posts.tests.test_offered_actions.LegacyPostPresenter"}
        swappable._cache.pop(POST_PRESENTER_KEY, None)
        try:
            payload = {"kind": "ticket", "body": "Lamp", "category": "lights", "client_key": "k-legacy"}
            first = client_for(author).post(f"{V1}/posts/", payload, format="json")
            again = client_for(author).post(f"{V1}/posts/", payload, format="json")
        finally:
            swappable._cache.pop(POST_PRESENTER_KEY, None)
        assert first.status_code == 201, first.content
        assert first.json()["replayed"] is False
        assert again.status_code == 200 and again.json()["replayed"] is True
