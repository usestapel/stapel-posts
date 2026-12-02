"""Tracked requests: per-transition actors, notes, idempotent and
conflicting moves, assignment, numbering, due-time seam, filters, the
"needs attention first" ordering, the permission matrix and read policies."""
import datetime

import pytest
from django.utils import timezone

from stapel_posts.models import Post, PostAssignment, PostCounter

from .factories import make_post
from .fakes import Space, SpaceScope, _FakeFunction
from .helpers import V1, ids, key

pytestmark = pytest.mark.django_db

PROCESS = "capability:ticket.process"
#: A neutral seven-state helpdesk lifecycle: the processing side moves a
#: ticket, the author confirms the result or sends it back.
TICKET_LIFECYCLE = {
    "initial": "new",
    "states": {
        "new": {"label": "t.new"},
        "accepted": {"label": "t.accepted"},
        "in_progress": {"label": "t.in_progress"},
        "escalated": {"label": "t.escalated"},
        "done": {"label": "t.done", "stops_due": True},
        "closed": {"label": "t.closed", "terminal": True},
        "rejected": {"label": "t.rejected", "terminal": True},
    },
    "transitions": {
        "new": ["accepted", "in_progress", "escalated", {"to": "rejected", "note": "required"}],
        "accepted": ["in_progress", "escalated"],
        "in_progress": ["escalated", "done"],
        "escalated": ["in_progress"],
        "done": [["closed", "author"], {"to": "in_progress", "actor": "author", "note": "required"}],
    },
    "transition_capability": "ticket.process",
    "due_hours": 72,
}
TICKET = {"lifecycle": "ticket", "read": "author", "author_edits": "initial", "title": "optional",
          "categories": ["lights", "roads", "other"], "category_required": True,
          "notify_assigned": "posts.assigned"}


class OverrideDue(_FakeFunction):
    name = "test.due_hours"

    def __call__(self, payload):
        self.calls.append(dict(payload))
        if self.fail:
            raise RuntimeError("down")
        return {"due_hours": 24}


class AssigningScope(SpaceScope):
    def member_holds(self, scope_key, user_id, capability):
        return scope_key == "ws-1" and (str(user_id), capability) in Space.capabilities

    def members_holding(self, scope_key, capability, limit):
        if scope_key != "ws-1":
            return []
        return sorted(u for u, cap in Space.capabilities if cap == capability)[:limit]


@pytest.fixture
def desk(settings, space):
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope",
        "KINDS": {"ticket": TICKET},
        "LIFECYCLES": {"ticket": TICKET_LIFECYCLE},
        "DISCUSSION_FUNCTION": "",
    }
    return space


def _user(name):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username=name, email=f"{name}@example.com", password="x")


@pytest.fixture
def cast(desk):
    author, agent, other, outsider = (_user(n) for n in ("author", "agent", "other", "outsider"))
    desk.add(author)
    desk.add(other)
    desk.add(agent, "ticket.process")
    return author, agent, other, outsider


def _file(client, **extra):
    r = client.post(f"{V1}/posts/", {"kind": "ticket", "body": "Lamp is out", "category": "lights", **extra},
                    format="json")
    assert r.status_code in (200, 201), r.content
    return r.json()


def _move(client, pid, to, **extra):
    return client.post(f"{V1}/posts/{pid}/transition/", {"to_state": to, **extra}, format="json")


class TestActors:
    def test_full_path_with_author_confirmation(self, cast, client_for, captured_events):
        author, agent, _, _ = cast
        pid = _file(client_for(author))["id"]
        for to in ("accepted", "in_progress", "done"):
            assert _move(client_for(agent), pid, to).status_code == 200
        assert _move(client_for(agent), pid, "closed").status_code == 403
        view = client_for(author).get(f"{V1}/posts/{pid}/").json()
        assert [s["name"] for s in view["transitions"]] == ["closed", "in_progress"]
        r = _move(client_for(author), pid, "closed")
        assert r.status_code == 200 and r.json()["state"]["terminal"] is True
        moves = [e.payload["to_state"] for e in captured_events if e.event_type == "posts.post.state_changed"]
        assert moves == ["accepted", "in_progress", "done", "closed"]

    def test_author_sends_back_with_a_reason(self, cast, client_for):
        author, agent, _, _ = cast
        pid = _file(client_for(author))["id"]
        for to in ("in_progress", "done"):
            _move(client_for(agent), pid, to)
        r = _move(client_for(author), pid, "in_progress")
        assert r.status_code == 400 and key(r) == "error.400.posts_note_required"
        r = _move(client_for(author), pid, "in_progress", note="Still dark")
        assert r.status_code == 200 and r.json()["state"]["name"] == "in_progress"

    def test_reject_needs_a_reason(self, cast, client_for):
        author, agent, _, _ = cast
        pid = _file(client_for(author))["id"]
        assert key(_move(client_for(agent), pid, "rejected")) == "error.400.posts_note_required"
        assert _move(client_for(agent), pid, "rejected", note="Duplicate").status_code == 200

    def test_author_cannot_take_the_processing_side(self, cast, client_for):
        author, _, _, _ = cast
        pid = _file(client_for(author))["id"]
        assert _move(client_for(author), pid, "accepted").status_code == 403


class TestReplaysAndConflicts:
    def test_repeating_a_move_writes_nothing(self, cast, client_for, captured_events):
        author, agent, _, _ = cast
        pid = _file(client_for(author))["id"]
        assert _move(client_for(agent), pid, "accepted").status_code == 200
        again = _move(client_for(agent), pid, "accepted", from_state="new")
        assert again.status_code == 200 and again.json()["state"]["name"] == "accepted"
        moves = [e for e in captured_events if e.event_type == "posts.post.state_changed"]
        assert len(moves) == 1

    def test_stale_view_is_a_conflict(self, cast, client_for):
        author, agent, _, _ = cast
        pid = _file(client_for(author))["id"]
        _move(client_for(agent), pid, "accepted")
        r = _move(client_for(agent), pid, "escalated", from_state="new")
        assert r.status_code == 409 and key(r) == "error.409.posts_state_conflict"
        assert r.json()["params"] == {"state": "accepted"}


class TestNumbering:
    def test_numbers_per_scope_and_kind(self, cast, client_for):
        author = cast[0]
        a = _file(client_for(author))
        b = _file(client_for(author))
        note = client_for(author).post(f"{V1}/posts/", {"kind": "post", "body": "x"}, format="json").json()
        assert (a["scope_seq"], b["scope_seq"], note["scope_seq"]) == (1, 2, 1)
        assert ids(client_for(author).get(f"{V1}/posts/?q=%232")) == [b["id"]]

    def test_deleted_numbers_are_never_reused(self, cast, client_for):
        author = cast[0]
        a = _file(client_for(author))
        Post.objects.filter(pk=a["id"]).delete()
        assert _file(client_for(author))["scope_seq"] == 2

    def test_first_counter_race_falls_back_to_increment(self, cast):
        """Two creators both miss the counter row; the loser of the insert
        increments the winner's row instead of failing or reusing 1."""
        from stapel_posts.services.posts import next_scope_seq

        PostCounter.objects.create(scope_key="ws-1", kind="ticket", value=1)
        real_update = type(PostCounter.objects.all()).update
        calls = []

        def miss_once(self, **kw):
            calls.append(1)
            return 0 if len(calls) == 1 else real_update(self, **kw)

        from unittest import mock

        with mock.patch.object(type(PostCounter.objects.all()), "update", miss_once):
            assert next_scope_seq("ws-1", "ticket") == 2


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_concurrent_creators_get_distinct_numbers(settings, space):
    """Real concurrency: N threads create in one (scope, kind) at once."""
    import threading

    from django.db import connection

    from stapel_posts.services import posts as svc

    if connection.vendor != "postgresql":
        pytest.fail("run with STAPEL_POSTS_TEST_DATABASE=postgres (marker 'postgres')")
    barrier = threading.Barrier(8)
    results, errors = [], []

    def worker():
        from django.db import connection as conn
        from django.db import transaction

        try:
            barrier.wait()
            with transaction.atomic():
                results.append(svc.next_scope_seq("ws-race", "ticket"))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            conn.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sorted(results) == list(range(1, 9))


class TestDue:
    def test_scope_override_of_due_hours(self, cast, client_for, settings):
        fake = OverrideDue()
        fake.install()
        try:
            settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "DUE_HOURS_FUNCTION": fake.name}
            post = Post.objects.get(pk=_file(client_for(cast[0]))["id"])
            assert post.due_at - post.created_at == datetime.timedelta(hours=24)
            assert fake.calls[0]["scope_key"] == "ws-1" and fake.calls[0]["due_hours"] == 72
            fake.fail = True
            post = Post.objects.get(pk=_file(client_for(cast[0]))["id"])
            assert post.due_at - post.created_at == datetime.timedelta(hours=72)
        finally:
            fake.uninstall()

    def test_waiting_on_the_author_is_never_overdue(self, cast, client_for):
        author, agent, _, _ = cast
        past = timezone.now() - datetime.timedelta(hours=1)
        late = make_post(author, kind="ticket", state="in_progress", due_at=past, category="lights")
        waiting = make_post(author, kind="ticket", state="done", due_at=past, category="lights")
        client = client_for(agent)
        assert ids(client.get(f"{V1}/posts/?overdue=true")) == [late.pk]
        assert client.get(f"{V1}/posts/{waiting.pk}/").json()["overdue"] is False


class TestFilters:
    def test_state_in_terminal_and_assignee(self, cast, client_for):
        author, agent, _, _ = cast
        a = make_post(author, kind="ticket", state="new")
        b = make_post(author, kind="ticket", state="in_progress", assignee_id=str(agent.pk))
        c = make_post(author, kind="ticket", state="closed")
        client = client_for(agent)
        assert ids(client.get(f"{V1}/posts/?state__in=new,in_progress")) == [b.pk, a.pk]
        assert ids(client.get(f"{V1}/posts/?terminal=true")) == [c.pk]
        assert ids(client.get(f"{V1}/posts/?terminal=false")) == [b.pk, a.pk]
        assert ids(client.get(f"{V1}/posts/?assignee=me")) == [b.pk]
        assert ids(client.get(f"{V1}/posts/?assignee=none&terminal=false")) == [a.pk]


class TestAttention:
    def test_needs_attention_first(self, cast, client_for):
        author, agent, _, _ = cast
        now = timezone.now()
        hour = datetime.timedelta(hours=1)
        closed_old = make_post(author, kind="ticket", state="closed", state_changed_at=now - 5 * hour)
        closed_new = make_post(author, kind="ticket", state="rejected", state_changed_at=now - hour)
        paused = make_post(author, kind="ticket", state="done", due_at=now - hour, assignee_id="9")
        open_late_due = make_post(author, kind="ticket", state="in_progress", due_at=now + 9 * hour,
                                  assignee_id="9")
        open_soon_due = make_post(author, kind="ticket", state="in_progress", due_at=now + 2 * hour,
                                  assignee_id="9")
        waiting = make_post(author, kind="ticket", state="new", due_at=now + 5 * hour)
        unassigned = make_post(author, kind="ticket", state="accepted", due_at=now + 6 * hour)
        very_late = make_post(author, kind="ticket", state="in_progress", due_at=now - 3 * hour,
                              assignee_id="9")
        late = make_post(author, kind="ticket", state="new", due_at=now - hour)
        r = client_for(agent).get(f"{V1}/posts/?ordering=attention&limit=4")
        assert ids(r) == [very_late.pk, late.pk, waiting.pk, unassigned.pk]
        assert r.json()["next_anchor"] == 4 and r.json()["has_next"] is True
        r2 = client_for(agent).get(f"{V1}/posts/?ordering=attention&limit=4&anchor=4")
        assert ids(r2) == [open_soon_due.pk, open_late_due.pk, paused.pk, closed_new.pk]
        back = r2.json()["prev_anchor"]
        assert back == 5
        r0 = client_for(agent).get(f"{V1}/posts/?ordering=attention&limit=4&anchor={back}&direction=prev")
        assert ids(r0) == ids(r) and r0.json()["has_prev"] is False
        r3 = client_for(agent).get(f"{V1}/posts/?ordering=attention&limit=4&anchor=8")
        assert ids(r3) == [closed_old.pk] and r3.json()["has_next"] is False


class TestAssignment:
    def test_assign_reassign_with_history(self, cast, client_for, captured_events, desk,
                                          monkeypatch, django_capture_on_commit_callbacks):
        author, agent, other, _ = cast
        helper = _user("helper")
        desk.add(helper, "ticket.process")
        sent = []
        monkeypatch.setattr(
            "stapel_core.notifications.publish.request_notification",
            lambda kind, **kw: sent.append((kind, kw["user_id"])) or True,
        )
        pid = _file(client_for(author))["id"]
        client = client_for(agent)
        with django_capture_on_commit_callbacks(execute=True):
            r = client.post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(helper.pk)}, format="json")
        assert r.status_code == 200 and r.json()["assignee_id"] == str(helper.pk)
        assert sent == [("posts.assigned", str(helper.pk))]
        client.post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(agent.pk), "note": "mine"}, format="json")
        client.post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(agent.pk)}, format="json")
        rows = client_for(author).get(f"{V1}/posts/{pid}/assignments/").json()
        assert [(r["previous_assignee_id"], r["assignee_id"]) for r in rows] == [
            ("", str(helper.pk)), (str(helper.pk), str(agent.pk))]
        assert PostAssignment.objects.filter(post_id=pid).count() == 2
        events = [e.payload for e in captured_events if e.event_type == "posts.post.assigned"]
        assert [e["assignee_id"] for e in events] == [str(helper.pk), str(agent.pk)]

    def test_assignee_must_hold_the_capability(self, cast, client_for):
        author, agent, other, _ = cast
        pid = _file(client_for(author))["id"]
        r = client_for(agent).post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(other.pk)}, format="json")
        assert r.status_code == 400 and key(r) == "error.400.posts_assignee_invalid"

    def test_author_cannot_assign(self, cast, client_for):
        author, agent, _, _ = cast
        pid = _file(client_for(author))["id"]
        r = client_for(author).post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(agent.pk)}, format="json")
        assert r.status_code == 403

    def test_provider_without_member_holds_is_503(self, cast, client_for, settings):
        author, agent, _, _ = cast
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS,
                                 "SCOPE_PROVIDER": "stapel_posts.tests.fakes.SpaceScope"}
        pid = _file(client_for(author))["id"]
        r = client_for(agent).post(f"{V1}/posts/{pid}/assign/", {"assignee_id": str(agent.pk)}, format="json")
        assert r.status_code == 503 and key(r) == "error.503.posts_assignee_unverifiable"


class TestReadPolicy:
    @pytest.mark.parametrize("policy, other_sees", [("author", False), ("scope", True)])
    def test_read_policy(self, cast, client_for, settings, policy, other_sees):
        author, agent, other, outsider = cast
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": {"ticket": {**TICKET, "read": policy}}}
        pid = _file(client_for(author))["id"]
        assert client_for(author).get(f"{V1}/posts/{pid}/").status_code == 200
        assert client_for(agent).get(f"{V1}/posts/{pid}/").status_code == 200
        assert (client_for(other).get(f"{V1}/posts/{pid}/").status_code == 200) is other_sees
        assert (ids(client_for(other).get(f"{V1}/posts/")) == [pid]) is other_sees
        assert client_for(outsider).get(f"{V1}/posts/{pid}/").status_code == 404
        assert client_for(outsider).get(f"{V1}/posts/").status_code == 403


#: (actor, action) -> expected status. "author" filed the ticket, "agent"
#: holds the processing capability, "other" is a plain member, "outsider"
#: is not in the scope.
MATRIX = [
    ("author", "read", 200), ("agent", "read", 200), ("other", "read", 404), ("outsider", "read", 404),
    ("author", "accept", 403), ("agent", "accept", 200), ("other", "accept", 404),
    ("outsider", "accept", 404),
    ("author", "assign", 403), ("agent", "assign", 200), ("other", "assign", 404),
    ("author", "edit", 200), ("agent", "edit", 403), ("other", "edit", 404),
    ("author", "delete", 204), ("agent", "delete", 403), ("other", "delete", 404),
    ("author", "history", 200), ("agent", "history", 200), ("other", "history", 404),
]


@pytest.mark.parametrize("who, action, expected", MATRIX)
def test_permission_matrix(cast, client_for, who, action, expected):
    author, agent, other, outsider = cast
    users = {"author": author, "agent": agent, "other": other, "outsider": outsider}
    pid = _file(client_for(author))["id"]
    client = client_for(users[who])
    url = f"{V1}/posts/{pid}/"
    r = {
        "read": lambda: client.get(url),
        "accept": lambda: _move(client, pid, "accepted"),
        "assign": lambda: client.post(f"{url}assign/", {"assignee_id": str(agent.pk)}, format="json"),
        "edit": lambda: client.patch(url, {"body": "more detail"}, format="json"),
        "delete": lambda: client.delete(url),
        "history": lambda: client.get(f"{url}history/"),
    }[action]()
    assert r.status_code == expected, (who, action, r.content)
