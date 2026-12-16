"""Lifecycles: initial state, allowed moves, history, overdue, notifications."""
import datetime

import pytest
from django.utils import timezone

from stapel_posts.models import Post, PostStateChange

from .factories import make_post
from .helpers import V1, ids, key
from .test_posts import APPEAL, LIFECYCLE

pytestmark = pytest.mark.django_db


@pytest.fixture
def appeals(settings, space):
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "KINDS": {"appeal": {**APPEAL, "read": "scope"}},
        "LIFECYCLES": {"appeal": {**LIFECYCLE, "due_hours": 72}},
    }
    return space


@pytest.fixture
def processor(db):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username="board", email="b@example.com", password="x")


def _file(client):
    r = client.post(f"{V1}/posts/", {"kind": "appeal", "title": "Яма на дороге", "body": "У дома 12"},
                    format="json")
    assert r.status_code == 201, r.content
    return r.json()


def test_created_in_initial_state_with_history_and_due(appeals, user, client_for):
    appeals.add(user)
    body = _file(client_for(user))
    assert body["state"] == {"name": "new", "label": "s.new", "terminal": False, "stops_due": False,
                             "finished": False}
    assert body["transitions"] == []
    post = Post.objects.get(pk=body["id"])
    assert post.due_at - post.created_at == datetime.timedelta(hours=72)
    assert list(post.state_changes.filter(axis="state").values_list("from_state", "to_state")) == [("", "new")]


def test_processor_moves_along_allowed_transitions(appeals, user, processor, client_for, captured_events):
    appeals.add(user)
    appeals.add(processor, "posts.appeal.process")
    post_id = _file(client_for(user))["id"]
    client = client_for(processor)
    assert [s["name"] for s in client.get(f"{V1}/posts/{post_id}/").json()["transitions"]] == ["in_progress"]

    skip = client.post(f"{V1}/posts/{post_id}/transition/", {"to_state": "resolved"}, format="json")
    assert skip.status_code == 409 and key(skip) == "error.409.posts_transition_not_allowed"

    r = client.post(f"{V1}/posts/{post_id}/transition/", {"to_state": "in_progress", "note": "Взяли"},
                    format="json")
    assert r.status_code == 200 and r.json()["state"]["name"] == "in_progress"
    r = client.post(f"{V1}/posts/{post_id}/transition/", {"to_state": "resolved"}, format="json")
    assert r.json()["state"]["terminal"] is True and r.json()["transitions"] == []

    history = client_for(user).get(f"{V1}/posts/{post_id}/history/?axis=state").json()
    assert [(h["from_state"] and h["from_state"]["name"], h["to_state"]["name"]) for h in history] == [
        (None, "new"), ("new", "in_progress"), ("in_progress", "resolved"),
    ]
    assert history[1]["note"] == "Взяли" and history[1]["actor_id"] == str(processor.pk)
    moves = [e.payload["to_state"] for e in captured_events if e.event_type == "posts.post.state_changed"]
    assert moves == ["in_progress", "resolved"]


def test_author_cannot_move_their_own_appeal(appeals, user, client_for):
    appeals.add(user)
    post_id = _file(client_for(user))["id"]
    r = client_for(user).post(f"{V1}/posts/{post_id}/transition/", {"to_state": "in_progress"},
                              format="json")
    assert r.status_code == 403


def test_kind_without_lifecycle_has_no_transitions(appeals, user, client_for):
    appeals.add(user, "posts.appeal.process")
    post = make_post(user)
    r = client_for(user).post(f"{V1}/posts/{post.pk}/transition/", {"to_state": "x"}, format="json")
    assert r.status_code == 400 and key(r) == "error.400.posts_no_lifecycle"


def test_author_is_notified_of_a_move(appeals, user, processor, client_for, monkeypatch,
                                      django_capture_on_commit_callbacks):
    sent = []
    monkeypatch.setattr(
        "stapel_core.notifications.publish.request_notification",
        lambda kind, **kw: sent.append((kind, kw["user_id"], kw["variables"]["to_state"])),
    )
    appeals.add(user)
    appeals.add(processor, "posts.appeal.process")
    post_id = _file(client_for(user))["id"]
    with django_capture_on_commit_callbacks(execute=True):
        client_for(processor).post(f"{V1}/posts/{post_id}/transition/", {"to_state": "in_progress"},
                                   format="json")
    assert sent == [("posts.state_changed", str(user.pk), "in_progress")]


def test_overdue_flag_and_filter(appeals, user, client_for):
    appeals.add(user)
    past = timezone.now() - datetime.timedelta(hours=1)
    late = make_post(user, kind="appeal", title="a", state="new", due_at=past)
    done = make_post(user, kind="appeal", title="b", state="resolved", due_at=past)
    fresh = make_post(user, kind="appeal", title="c", state="new",
                      due_at=timezone.now() + datetime.timedelta(hours=1))
    client = client_for(user)
    assert ids(client.get(f"{V1}/posts/?overdue=true")) == [late.pk]
    assert ids(client.get(f"{V1}/posts/?overdue=false")) == [fresh.pk, done.pk]
    flags = {i["id"]: i["overdue"] for i in client.get(f"{V1}/posts/").json()["items"]}
    assert flags == {late.pk: True, done.pk: False, fresh.pk: False}


def test_state_filter(appeals, user, client_for):
    appeals.add(user)
    a = make_post(user, kind="appeal", title="a", state="new")
    make_post(user, kind="appeal", title="b", state="resolved")
    assert ids(client_for(user).get(f"{V1}/posts/?state=new")) == [a.pk]


def test_history_rows_survive_as_written(appeals, user, processor, client_for):
    appeals.add(user)
    appeals.add(processor, "posts.appeal.process")
    post_id = _file(client_for(user))["id"]
    client_for(processor).post(f"{V1}/posts/{post_id}/transition/", {"to_state": "in_progress"},
                               format="json")
    assert PostStateChange.objects.filter(post_id=post_id, axis="state").count() == 2
