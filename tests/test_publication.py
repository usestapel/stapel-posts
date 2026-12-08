"""Publication: drafts, premoderation, publish/unpublish, categories,
audience, expiry, important announcements, idempotent create."""
import datetime

import pytest
from django.utils import timezone

from stapel_posts.models import ContentStatus, Post, PostAudience

from .helpers import V1, ids, key

pytestmark = pytest.mark.django_db

BULLETIN = {
    "write_capability": "bulletin.write",
    "publish_capability": "bulletin.publish",
    "moderate_capability": "bulletin.publish",
    "premoderation": True,
    "drafts": True,
    "title": "required",
    "categories": {"announcement": {"label": "c.ann"}, "rules": {"label": "c.rules"}},
    "category_required": True,
    "audience": True,
    "notify_important": "posts.important",
    "discussion": False,
}


@pytest.fixture
def board(settings, space, audience_fns):
    resolver, recipients = audience_fns
    recipients.keys = {"zone:north", "zone:south"}
    settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": {"bulletin": BULLETIN},
                             "DISCUSSION_FUNCTION": ""}
    return space, resolver, recipients


def _user(name):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username=name, email=f"{name}@example.com", password="x")


@pytest.fixture
def people(board):
    space, resolver, recipients = board
    chief, editor, north, south = (_user(n) for n in ("chief", "editor", "north", "south"))
    space.add(chief, "bulletin.write", "bulletin.publish")
    space.add(editor, "bulletin.write")
    space.add(north)
    space.add(south)
    resolver.membership = {str(north.pk): ["zone:north"], str(south.pk): ["zone:south"]}
    recipients.everyone = {str(u.pk) for u in (chief, editor, north, south)}
    return chief, editor, north, south


def _payload(**extra):
    return {"kind": "bulletin", "title": "Water off", "body": "Wednesday", "category": "announcement",
            **extra}


def _create(client, **extra):
    return client.post(f"{V1}/posts/", _payload(**extra), format="json")


def _move(client, post_id, to_status, note=""):
    return client.post(f"{V1}/posts/{post_id}/publication/", {"to_status": to_status, "note": note},
                       format="json")


class TestDrafts:
    def test_draft_is_seen_by_author_and_publisher_only(self, people, client_for, captured_events):
        chief, editor, north, _ = people
        r = _create(client_for(editor), status="draft", title="", category="")
        assert r.status_code == 201, r.content
        body = r.json()
        assert body["status"] == "draft" and body["published_at"] is None
        assert body["statuses"] == ["pending_moderation"]
        pid = body["id"]
        assert client_for(north).get(f"{V1}/posts/{pid}/").status_code == 404
        assert client_for(chief).get(f"{V1}/posts/{pid}/").status_code == 200
        assert ids(client_for(chief).get(f"{V1}/posts/?status=draft")) == [pid]
        assert ids(client_for(north).get(f"{V1}/posts/?status=draft")) == []
        assert [e.event_type for e in captured_events] == ["posts.post.created"]

    def test_submitting_an_incomplete_draft_is_refused(self, people, client_for):
        _, editor, _, _ = people
        pid = _create(client_for(editor), status="draft", title="").json()["id"]
        r = _move(client_for(editor), pid, "pending_moderation")
        assert r.status_code == 400 and key(r) == "error.400.posts_title_required"

    def test_kind_without_drafts_refuses_a_draft(self, people, client_for, settings):
        chief = people[0]
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS,
                                 "KINDS": {"bulletin": {**BULLETIN, "drafts": False}}}
        r = _create(client_for(chief), status="draft")
        assert r.status_code == 400 and key(r) == "error.400.posts_status_not_allowed"


class TestPremoderation:
    def test_editor_cannot_publish_directly(self, people, client_for):
        editor = people[1]
        r = _create(client_for(editor))
        assert r.status_code == 403

    def test_submit_approve_publishes_once(self, people, client_for, captured_events):
        chief, editor, north, _ = people
        pid = _create(client_for(editor), status="pending_moderation").json()["id"]
        assert client_for(north).get(f"{V1}/posts/{pid}/").status_code == 404
        assert _move(client_for(editor), pid, "published").status_code == 403
        r = _move(client_for(chief), pid, "published")
        assert r.status_code == 200 and r.json()["status"] == "published"
        assert r.json()["published_at"] is not None
        again = _move(client_for(chief), pid, "published")
        assert again.status_code == 200
        published = [e.payload for e in captured_events if e.event_type == "posts.post.published"]
        assert len(published) == 1 and published[0]["first"] is True
        assert client_for(north).get(f"{V1}/posts/{pid}/").status_code == 200

    def test_return_to_draft_keeps_the_note(self, people, client_for):
        chief, editor, _, _ = people
        pid = _create(client_for(editor), status="pending_moderation").json()["id"]
        r = _move(client_for(chief), pid, "draft", "Fix the date")
        assert r.json()["status"] == "draft"
        history = client_for(editor).get(f"{V1}/posts/{pid}/history/?axis=status").json()
        assert [(h["from_state"] and h["from_state"]["name"], h["to_state"]["name"], h["note"])
                for h in history] == [(None, "pending_moderation", ""),
                                      ("pending_moderation", "draft", "Fix the date")]
        assert all(h["axis"] == "status" for h in history)

    def test_reject_hides_from_readers(self, people, client_for):
        chief, editor, north, _ = people
        pid = _create(client_for(editor), status="pending_moderation").json()["id"]
        assert _move(client_for(chief), pid, "unpublished", "No").json()["status"] == "unpublished"
        assert client_for(north).get(f"{V1}/posts/{pid}/").status_code == 404
        assert client_for(editor).get(f"{V1}/posts/{pid}/").status_code == 200

    def test_impossible_move_is_409(self, people, client_for):
        chief = people[0]
        pid = _create(client_for(chief), status="draft").json()["id"]
        r = _move(client_for(chief), pid, "unpublished")
        assert r.status_code == 409 and key(r) == "error.409.posts_status_move_not_allowed"


class TestUnpublish:
    def test_unpublish_and_republish_keep_first_publication_date(self, people, client_for, captured_events):
        chief, _, north, _ = people
        body = _create(client_for(chief)).json()
        pid, first = body["id"], body["published_at"]
        assert _move(client_for(chief), pid, "unpublished").json()["status"] == "unpublished"
        assert ids(client_for(north).get(f"{V1}/posts/")) == []
        r = _move(client_for(chief), pid, "published")
        assert r.json()["published_at"] == first
        flags = [e.payload["first"] for e in captured_events if e.event_type == "posts.post.published"]
        assert flags == [True, False]
        statuses = [e.payload["to_status"] for e in captured_events
                    if e.event_type == "posts.post.status_changed"]
        assert statuses == ["unpublished", "published"]

    def test_edit_of_published_keeps_published_at(self, people, client_for):
        chief = people[0]
        body = _create(client_for(chief)).json()
        r = client_for(chief).patch(f"{V1}/posts/{body['id']}/", {"body": "Thursday"}, format="json")
        assert r.status_code == 200 and r.json()["published_at"] == body["published_at"]
        assert r.json()["edited_at"] is not None


class TestCategories:
    def test_unknown_and_missing_category(self, people, client_for):
        chief = people[0]
        r = _create(client_for(chief), category="sports")
        assert r.status_code == 400 and key(r) == "error.400.posts_category_unknown"
        r = _create(client_for(chief), category="")
        assert r.status_code == 400 and key(r) == "error.400.posts_category_required"

    def test_category_filter_and_label(self, people, client_for):
        chief = people[0]
        a = _create(client_for(chief)).json()
        b = _create(client_for(chief), category="rules").json()
        assert b["category"] == {"name": "rules", "label": "c.rules"}
        assert ids(client_for(chief).get(f"{V1}/posts/?category=rules")) == [b["id"]]
        assert set(ids(client_for(chief).get(f"{V1}/posts/?category=rules,announcement"))) == {a["id"], b["id"]}


class TestAudience:
    def test_addressed_post_reaches_its_audience_only(self, people, client_for, board):
        chief, _, north, south = people
        whole = _create(client_for(chief)).json()["id"]
        northern = _create(client_for(chief), audience=["zone:north"]).json()["id"]
        assert ids(client_for(north).get(f"{V1}/posts/")) == [northern, whole]
        assert ids(client_for(south).get(f"{V1}/posts/")) == [whole]
        assert client_for(south).get(f"{V1}/posts/{northern}/").status_code == 404
        assert ids(client_for(chief).get(f"{V1}/posts/")) == [northern, whole]
        assert PostAudience.objects.filter(post_id=northern).count() == 1

    def test_one_resolver_call_per_list_request(self, people, client_for, board):
        chief, _, north, _ = people
        resolver = board[1]
        for _ in range(5):
            _create(client_for(chief), audience=["zone:north"])
        resolver.calls.clear()
        assert len(ids(client_for(north).get(f"{V1}/posts/"))) == 5
        assert len(resolver.calls) == 1

    def test_unknown_key_and_not_allowed(self, people, client_for, settings):
        chief = people[0]
        r = _create(client_for(chief), audience=["zone:mars"])
        assert r.status_code == 400 and key(r) == "error.400.posts_audience_invalid"
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS,
                                 "KINDS": {"bulletin": {**BULLETIN, "audience": False}}}
        r = _create(client_for(chief), audience=["zone:north"])
        assert r.status_code == 400 and key(r) == "error.400.posts_audience_not_allowed"

    def test_resolver_failure_is_503_not_an_empty_feed(self, people, client_for, board):
        chief, _, north, _ = people
        _create(client_for(chief), audience=["zone:north"])
        board[1].fail = True
        r = client_for(north).get(f"{V1}/posts/")
        assert r.status_code == 503 and key(r) == "error.503.posts_audience_unavailable"

    def test_changing_audience_applies_on_next_read(self, people, client_for):
        chief, _, north, south = people
        pid = _create(client_for(chief), audience=["zone:north"]).json()["id"]
        r = client_for(chief).patch(f"{V1}/posts/{pid}/", {"audience": ["zone:south"]}, format="json")
        assert r.json()["audience"] == ["zone:south"]
        assert client_for(north).get(f"{V1}/posts/{pid}/").status_code == 404
        assert client_for(south).get(f"{V1}/posts/{pid}/").status_code == 200

    def test_preview_counts_recipients(self, people, client_for):
        chief, _, north, _ = people
        r = client_for(chief).get(f"{V1}/posts/audience/?kind=bulletin&keys=zone:north,zone:mars")
        assert r.status_code == 200, r.content
        assert r.json() == {"keys": ["zone:north", "zone:mars"], "unknown_keys": ["zone:mars"], "recipients": 1}
        assert client_for(chief).get(f"{V1}/posts/audience/?kind=bulletin").json()["recipients"] == 4
        assert client_for(north).get(f"{V1}/posts/audience/?kind=bulletin").status_code == 403


class TestExpiry:
    def test_expired_hidden_from_feed_kept_in_archive(self, people, client_for):
        chief, _, north, _ = people
        live = _create(client_for(chief)).json()["id"]
        old = Post.objects.create(scope_key="ws-1", kind="bulletin", author_id=str(chief.pk), title="old",
                                  category="announcement", status=ContentStatus.PUBLISHED,
                                  expires_at=timezone.now() - datetime.timedelta(hours=1))
        client = client_for(north)
        assert ids(client.get(f"{V1}/posts/")) == [live]
        assert ids(client.get(f"{V1}/posts/?expired=true")) == [old.pk]
        assert ids(client.get(f"{V1}/posts/?expired=any")) == [old.pk, live]
        detail = client.get(f"{V1}/posts/{old.pk}/").json()
        assert detail["expired"] is True

    def test_expiry_in_the_past_is_refused(self, people, client_for):
        chief = people[0]
        past = (timezone.now() - datetime.timedelta(days=1)).isoformat()
        r = _create(client_for(chief), expires_at=past)
        assert r.status_code == 400 and key(r) == "error.400.posts_expires_in_past"


class TestImportant:
    def test_first_publication_announces_to_the_audience(self, people, client_for, monkeypatch,
                                                         django_capture_on_commit_callbacks):
        chief, editor, north, south = people
        sent = []
        monkeypatch.setattr(
            "stapel_core.notifications.publish.request_notification",
            lambda kind, **kw: sent.append((kind, kw["user_id"], kw["dedup_key"])) or True,
        )
        with django_capture_on_commit_callbacks(execute=True):
            body = _create(client_for(chief), audience=["zone:north"], important=True).json()
        assert sent == [("posts.important", str(north.pk), f"posts.important.{body['id']}.{north.pk}")]
        sent.clear()
        with django_capture_on_commit_callbacks(execute=True):
            _move(client_for(chief), body["id"], "unpublished")
            _move(client_for(chief), body["id"], "published")
            client_for(chief).patch(f"{V1}/posts/{body['id']}/", {"body": "x"}, format="json")
        assert sent == []

    def test_whole_scope_announcement_skips_the_actor(self, people, client_for, monkeypatch,
                                                      django_capture_on_commit_callbacks):
        chief = people[0]
        sent = []
        monkeypatch.setattr(
            "stapel_core.notifications.publish.request_notification",
            lambda kind, **kw: sent.append(kw["user_id"]) or True,
        )
        with django_capture_on_commit_callbacks(execute=True):
            _create(client_for(chief), important=True)
        assert len(sent) == 3 and str(chief.pk) not in sent

    def test_published_event_carries_importance_and_audience(self, people, client_for, captured_events):
        chief = people[0]
        _create(client_for(chief), audience=["zone:south"], important=True)
        event = next(e.payload for e in captured_events if e.event_type == "posts.post.published")
        assert event["important"] is True and event["audience"] == ["zone:south"]
        assert event["category"] == "announcement" and event["first"] is True


class TestIdempotency:
    def test_replay_returns_the_same_post(self, people, client_for, captured_events):
        chief = people[0]
        first = _create(client_for(chief), client_key="op-1")
        again = _create(client_for(chief), client_key="op-1", title="Different")
        assert first.status_code == 201 and again.status_code == 200
        assert again.json()["id"] == first.json()["id"] and again.json()["title"] == "Water off"
        assert Post.objects.filter(client_key="op-1").count() == 1
        assert len([e for e in captured_events if e.event_type == "posts.post.created"]) == 1

    def test_keys_are_per_author(self, people, client_for):
        chief, _, north, _ = people
        a = _create(client_for(chief), client_key="op-1").json()["id"]
        b = client_for(north).post(f"{V1}/posts/", {"kind": "post", "body": "hi", "client_key": "op-1"},
                                   format="json").json()["id"]
        assert a != b

    def test_lost_race_returns_the_winner(self, people, client_for, monkeypatch):
        """The read before the insert misses a concurrent insert; the unique
        constraint catches it and the winner is returned."""
        from stapel_posts.services import posts as svc

        chief = people[0]
        winner = _create(client_for(chief), client_key="op-9").json()["id"]
        real = svc._replay
        calls = []

        def stale_first(author, kind, client_key, scope_key):
            calls.append(1)
            return None if len(calls) == 1 else real(author, kind, client_key, scope_key)

        monkeypatch.setattr(svc, "_replay", stale_first)
        r = _create(client_for(chief), client_key="op-9")
        assert r.status_code == 200 and r.json()["id"] == winner


class TestKinds:
    def test_kinds_endpoint_describes_the_viewer(self, people, client_for):
        chief, editor, north, _ = people
        def kind_of(user):
            return next(k for k in client_for(user).get(f"{V1}/posts/kinds/").json() if k["name"] == "bulletin")
        k = kind_of(chief)
        assert k["categories"] == [{"name": "announcement", "label": "c.ann"}, {"name": "rules", "label": "c.rules"}]
        assert (k["can_write"], k["can_publish"], k["drafts"], k["premoderation"]) == (True, True, True, True)
        assert (kind_of(editor)["can_write"], kind_of(editor)["can_publish"]) == (True, False)
        assert (kind_of(north)["can_write"], kind_of(north)["can_publish"]) == (False, False)
