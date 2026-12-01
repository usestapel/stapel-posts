"""Guards around the publication workflow: premoderation cannot be bypassed
by an edit, editorial history stays with the editors, a moderation restore
returns a post to where it was, the recipients preview answers only for a
kind that addresses audiences, and a merge survives a shared client key."""
import pytest

from stapel_posts.models import ContentStatus, Post

from .factories import make_post
from .helpers import V1, key
from .test_publication import _create, _move, board, people  # noqa: F401 — fixtures

pytestmark = pytest.mark.django_db


def _published_by_editor(chief, editor, client_for):
    pid = _create(client_for(editor), status="pending_moderation").json()["id"]
    assert _move(client_for(chief), pid, "published").status_code == 200
    return pid


class TestPremoderatedEdits:
    def test_author_without_publish_right_cannot_change_a_live_post(self, people, client_for):  # noqa: F811
        chief, editor, north, _ = people
        pid = _published_by_editor(chief, editor, client_for)
        r = client_for(editor).patch(f"{V1}/posts/{pid}/", {"body": "unreviewed"}, format="json")
        assert r.status_code == 409 and key(r) == "error.409.posts_not_editable"
        r = client_for(editor).patch(f"{V1}/posts/{pid}/", {"audience": ["zone:south"]}, format="json")
        assert r.status_code == 409
        assert client_for(editor).get(f"{V1}/posts/{pid}/").json()["editable"] is False
        assert Post.objects.get(pk=pid).body == "Wednesday"

    def test_publisher_still_edits_and_author_edits_before_review(self, people, client_for):  # noqa: F811
        chief, editor, _, _ = people
        pid = _published_by_editor(chief, editor, client_for)
        r = client_for(chief).patch(f"{V1}/posts/{pid}/", {"body": "fixed"}, format="json")
        assert r.status_code == 200 and r.json()["editable"] is True
        pending = _create(client_for(editor), status="pending_moderation").json()["id"]
        r = client_for(editor).patch(f"{V1}/posts/{pending}/", {"body": "better"}, format="json")
        assert r.status_code == 200 and r.json()["editable"] is True


class TestEditorialHistory:
    def test_readers_do_not_see_publication_moves_or_their_notes(self, people, client_for):  # noqa: F811
        chief, editor, north, _ = people
        pid = _create(client_for(editor), status="pending_moderation").json()["id"]
        assert _move(client_for(chief), pid, "draft", note="internal remark").status_code == 200
        assert _move(client_for(editor), pid, "pending_moderation").status_code == 200
        assert _move(client_for(chief), pid, "published").status_code == 200
        reader = client_for(north).get(f"{V1}/posts/{pid}/history/")
        assert reader.status_code == 200
        assert [row for row in reader.json() if row["axis"] == "status"] == []
        for editor_side in (chief, editor):
            rows = client_for(editor_side).get(f"{V1}/posts/{pid}/history/").json()
            assert "internal remark" in [row["note"] for row in rows]


class TestModerationRestore:
    @pytest.mark.parametrize("before", [ContentStatus.PENDING_MODERATION, ContentStatus.UNPUBLISHED,
                                        ContentStatus.DRAFT])
    def test_approval_returns_the_post_to_its_status_before_the_block(self, user, before):
        from stapel_posts.services.publication import set_status

        post = make_post(user, status=before)
        set_status(post.pk, ContentStatus.BLOCKED)
        set_status(post.pk, ContentStatus.PUBLISHED)
        post.refresh_from_db()
        assert post.status == before and post.published_at is None

    def test_a_blocked_live_post_is_published_again(self, user):
        from stapel_posts.services.publication import set_status

        post = make_post(user)
        set_status(post.pk, ContentStatus.BLOCKED)
        set_status(post.pk, ContentStatus.PUBLISHED)
        post.refresh_from_db()
        assert post.status == ContentStatus.PUBLISHED


class TestPreview:
    def test_kind_without_audience_answers_no_counts(self, people, client_for, settings):  # noqa: F811
        _, _, north, _ = people
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS,
                                 "KINDS": {**settings.STAPEL_POSTS["KINDS"], "note": {}}}
        r = client_for(north).get(f"{V1}/posts/audience/?kind=note&keys=zone:north")
        assert r.status_code == 400 and key(r) == "error.400.posts_audience_not_allowed"


def test_merge_keeps_both_posts_when_client_keys_collide(user):
    from stapel_posts.actions import merge_users

    guest = make_post("guest-7", client_key="k-1")
    own = make_post(user, client_key="k-1")
    result = merge_users("guest-7", str(user.pk))
    assert result["posts"] == 1
    guest.refresh_from_db()
    own.refresh_from_db()
    assert guest.author_id == str(user.pk) and own.client_key == "k-1" and guest.client_key == ""


def test_separate_assign_and_assignee_capabilities_see_author_only_posts(space, settings, client_for):
    from django.contrib.auth import get_user_model

    from .test_tracking import TICKET, TICKET_LIFECYCLE, _file

    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope",
        "KINDS": {"ticket": TICKET},
        "LIFECYCLES": {"ticket": {**TICKET_LIFECYCLE, "assign_capability": "ticket.assign",
                                  "assignee_capability": "ticket.handle"}},
        "DISCUSSION_FUNCTION": "",
    }
    make = get_user_model().objects.create_user
    author, lead, handler = (make(username=n, email=f"{n}@example.com", password="x")
                             for n in ("author", "lead", "handler"))
    space.add(author)
    space.add(lead, "ticket.assign")
    space.add(handler, "ticket.handle")
    pid = _file(client_for(author))["id"]
    assert client_for(lead).get(f"{V1}/posts/{pid}/").status_code == 200
    r = client_for(lead).post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(handler.pk)}, format="json")
    assert r.status_code == 200, r.content
    assert client_for(handler).get(f"{V1}/posts/{pid}/").status_code == 200
    assert [p["id"] for p in client_for(handler).get(f"{V1}/posts/?kind=ticket").json()["items"]] == [pid]
