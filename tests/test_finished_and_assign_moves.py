"""Finished states (the work is over, the state may still be left) and
lifecycle ``assign_moves`` (assigning someone moves the post in the same
transaction)."""
from types import SimpleNamespace

import pytest

from stapel_posts.checks import check_lifecycles
from stapel_posts.kinds import get_kind
from stapel_posts.models import HistoryAxis, Post, PostAssignment, PostStateChange

from .factories import make_post
from .helpers import V1, ids
from .test_tracking import _user

pytestmark = pytest.mark.django_db

PROCESS = "req.process"
LIFECYCLE = {
    "initial": "new",
    "states": {
        "new": {"label": "r.new"},
        "accepted": {"label": "r.accepted"},
        "in_progress": {"label": "r.in_progress"},
        "closed": {"label": "r.closed", "finished": True},
        "rejected": {"label": "r.rejected", "finished": True},
        "archived": {"label": "r.archived", "terminal": True},
    },
    "transitions": {
        "new": ["accepted", "in_progress", "closed", {"to": "rejected", "note": "required"}],
        "accepted": ["in_progress", "closed"],
        "in_progress": ["closed"],
        "closed": [["in_progress", "author"], "in_progress", "archived"],
        "rejected": ["new"],
    },
    "transition_capability": PROCESS,
    "assign_moves": {"new": "accepted"},
}
REQUEST = {"lifecycle": "request", "notify_state_change": "posts.state_changed",
           "notify_assigned": "posts.assigned", "author_unpublish": "initial", "author_delete": "initial"}


@pytest.fixture
def desk(settings, space):
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope",
        "KINDS": {"request": REQUEST},
        "LIFECYCLES": {"request": LIFECYCLE},
        "DISCUSSION_FUNCTION": "",
    }
    t = SimpleNamespace(author=_user("author"), agent=_user("agent"), helper=_user("helper"))
    space.add(t.author)
    space.add(t.agent, PROCESS)
    space.add(t.helper, PROCESS)
    return t


def _request(t, state="new", **extra):
    return make_post(t.author, kind="request", state=state, status="published", **extra)


class TestFinished:
    def test_finished_state_filters_and_reports(self, desk, client_for):
        lc = get_kind("request").lifecycle
        assert [s for s in lc.states if lc.is_finished(s)] == ["closed", "rejected", "archived"]
        assert lc.stops_due("closed") and not lc.is_terminal("closed")
        posts = {s: _request(desk, s) for s in ("new", "in_progress", "closed", "rejected", "archived")}
        client = client_for(desk.agent)

        def listed(query):
            return sorted(ids(client.get(f"{V1}/posts/?{query}")))

        assert listed("finished=true") == sorted(posts[s].pk for s in ("closed", "rejected", "archived"))
        assert listed("finished=false") == sorted(posts[s].pk for s in ("new", "in_progress"))
        # terminal keeps its meaning.
        assert listed("terminal=true") == [posts["archived"].pk]
        closed = client.get(f"{V1}/posts/{posts['closed'].pk}/").json()
        assert closed["state"] == {"name": "closed", "label": "r.closed", "terminal": False, "stops_due": True,
                                   "finished": True}
        assert closed["attention"] == "closed"
        assert {m["name"]: m["finished"] for m in closed["transitions"]} == {
            "in_progress": False, "archived": True}
        fresh = client.get(f"{V1}/posts/{posts['new'].pk}/").json()
        assert fresh["state"]["finished"] is False
        assert {m["name"]: m["finished"] for m in fresh["transitions"]}["closed"] is True
        kinds = {k["name"]: k for k in client.get(f"{V1}/posts/kinds/").json()}
        states = {s["name"]: s["finished"] for s in kinds["request"]["lifecycle"]["states"]}
        assert states == {"new": False, "accepted": False, "in_progress": False, "closed": True,
                          "rejected": True, "archived": True}
        ranked = ids(client.get(f"{V1}/posts/?ordering=attention&limit=10"))
        assert set(ranked[-3:]) == {posts[s].pk for s in ("closed", "rejected", "archived")}

    def test_finished_state_may_have_outgoing_rules(self, desk, client_for, settings):
        assert [f for f in check_lifecycles(None) if f.id == "stapel_posts.E002"] == []
        post = _request(desk, "closed")
        r = client_for(desk.author).post(f"{V1}/posts/{post.pk}/transition/", {"to_state": "in_progress"},
                                         format="json")
        assert r.status_code == 200 and r.json()["state"]["name"] == "in_progress"
        # A terminal state with outgoing rules is still E002.
        broken = {**LIFECYCLE, "transitions": {**LIFECYCLE["transitions"], "archived": ["new"]}}
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "LIFECYCLES": {"request": broken}}
        assert any("terminal state 'archived'" in f.msg for f in check_lifecycles(None))

    def test_assign_moves_are_checked(self, desk, settings):
        bad = {**LIFECYCLE, "assign_moves": {"nowhere": "accepted", "new": "limbo", "accepted": "accepted"}}
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "LIFECYCLES": {"request": bad}}
        messages = sorted(f.msg for f in check_lifecycles(None) if f.id == "stapel_posts.E002")
        assert any("assign_moves from unknown state 'nowhere'" in m for m in messages)
        assert any("assign_moves to unknown state 'limbo'" in m for m in messages)
        assert any("assign_moves self-loop on 'accepted'" in m for m in messages)

    @pytest.mark.parametrize("moves, problem", [
        ({"closed": "in_progress"}, "assign_moves from 'closed', a finished or terminal state"),
        ({"archived": "new"}, "assign_moves from 'archived', a finished or terminal state"),
        ({"new": "archived"}, "assign_moves 'new' -> 'archived' is not a declared transition"),
        ({"new": "rejected"}, "assign_moves 'new' -> 'rejected': every transition there requires a note"),
        ({"new": "accepted", "accepted": "in_progress"},
         "assign_moves chain 'new' -> 'accepted' -> 'in_progress'"),
    ])
    def test_unsafe_assign_moves_are_refused(self, desk, settings, moves, problem):
        bad = {**LIFECYCLE, "assign_moves": moves}
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "LIFECYCLES": {"request": bad}}
        messages = [f.msg for f in check_lifecycles(None) if f.id == "stapel_posts.E002"]
        assert any(problem in m for m in messages), messages
        # Nothing else is wrong with the lifecycle: every finding is about the entry.
        assert all("assign_moves" in m for m in messages), messages

    def test_safe_assign_moves_pass(self, desk, settings):
        # The inversion of the cases above: a declared, unchained move from
        # live states, with a rule that takes no required note.
        good = {**LIFECYCLE, "assign_moves": {"new": "accepted", "in_progress": "closed"}}
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "LIFECYCLES": {"request": good}}
        assert [f.msg for f in check_lifecycles(None) if f.id == "stapel_posts.E002"] == []

    def test_assign_never_moves_out_of_a_finished_state_at_runtime(self, desk, client_for, settings):
        """Even when the setting slips past E002 (checks not run), an
        assignment in a finished state or along an undeclared move leaves
        the state alone."""
        bad = {**LIFECYCLE, "assign_moves": {"closed": "in_progress", "accepted": "rejected"}}
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "LIFECYCLES": {"request": bad}}
        client = client_for(desk.agent)
        for state in ("closed", "accepted"):
            post = _request(desk, state)
            r = client.post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(desk.helper.pk)}, format="json")
            assert r.status_code == 200 and r.json()["state"]["name"] == state
            assert not PostStateChange.objects.filter(post=post, axis=HistoryAxis.STATE).exists()


class TestAssignMoves:
    def test_assign_moves_state_once(self, desk, client_for, captured_events, monkeypatch,
                                     django_capture_on_commit_callbacks):
        sent = []
        monkeypatch.setattr(
            "stapel_core.notifications.publish.request_notification",
            lambda kind, **kw: sent.append((kind, kw["user_id"], kw["variables"].get("to_state"))) or True,
        )
        post = _request(desk, "new")
        client = client_for(desk.agent)
        with django_capture_on_commit_callbacks(execute=True):
            r = client.post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(desk.helper.pk)}, format="json")
        assert r.status_code == 200 and r.json()["state"]["name"] == "accepted"
        moves = list(PostStateChange.objects.filter(post=post, axis=HistoryAxis.STATE))
        assert [(m.from_state, m.to_state, m.actor_id, m.note) for m in moves] == [
            ("new", "accepted", str(desk.agent.pk), "")]
        row = PostAssignment.objects.get(post=post)
        stored = Post.objects.get(pk=post.pk)
        assert stored.state == "accepted" and stored.state_changed_at == moves[0].created_at
        assigned = [e.payload for e in captured_events if e.event_type == "posts.post.assigned"]
        changed = [e.payload for e in captured_events if e.event_type == "posts.post.state_changed"]
        assert [a["state_change_id"] for a in assigned] == [str(moves[0].pk)]
        assert [(c["via"], c["assignment_id"], c["from_state"], c["to_state"], c["assignee_id"])
                for c in changed] == [("assign", str(row.pk), "new", "accepted", str(desk.helper.pk))]
        assert sorted(sent) == [("posts.assigned", str(desk.helper.pk), None),
                                ("posts.state_changed", str(desk.author.pk), "accepted")]

        # Reassigning in the target state moves nothing.
        client.post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(desk.agent.pk)}, format="json")
        # Unassigning moves nothing either.
        client.post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": ""}, format="json")
        held = _request(desk, "new", assignee_id=str(desk.helper.pk))
        client.post(f"{V1}/posts/{held.pk}/assign/", {"assignee_id": ""}, format="json")
        assert Post.objects.get(pk=held.pk).state == "new"
        assert PostStateChange.objects.filter(axis=HistoryAxis.STATE).count() == 1
        assigned = [e.payload for e in captured_events if e.event_type == "posts.post.assigned"]
        assert [a["state_change_id"] for a in assigned] == [str(moves[0].pk), None, None, None]
        assert len([e for e in captured_events if e.event_type == "posts.post.state_changed"]) == 1

    def test_a_refused_assignment_moves_nothing(self, desk, client_for, captured_events):
        post = _request(desk, "new")
        outsider = _user("outsider")
        r = client_for(desk.agent).post(f"{V1}/posts/{post.pk}/assign/", {"assignee_id": str(outsider.pk)},
                                        format="json")
        assert r.status_code == 400
        assert Post.objects.get(pk=post.pk).state == "new"
        assert not PostStateChange.objects.filter(post=post, axis=HistoryAxis.STATE).exists()
        assert captured_events == []

    def test_a_transition_says_so(self, desk, client_for, captured_events):
        post = _request(desk, "new")
        client_for(desk.agent).post(f"{V1}/posts/{post.pk}/transition/", {"to_state": "in_progress"},
                                    format="json")
        changed = [e.payload for e in captured_events if e.event_type == "posts.post.state_changed"]
        assert [(c["via"], c["assignment_id"]) for c in changed] == [("transition", None)]
