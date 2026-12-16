"""Per-post reach: a ``read: "post"`` kind whose posts are read either by
the whole scope or only by their author and the processing side, chosen by
the author and changeable later. The single read, the lists, every mounted
route, subject cards, ``readers_among`` and important announcements follow
the same rule; a row without a stamped reach is private."""
from types import SimpleNamespace

import pytest
from django.urls import URLPattern

from stapel_posts.functions import subject_cards
from stapel_posts.models import ContentStatus, HistoryAxis, Post, PostStateChange
from stapel_posts.services import audience as audience_service
from stapel_posts.services.access import readers_among, request_for, sees_all_of_kind

from .factories import make_post
from .helpers import V1, ids, key
from .test_tracking import _user

pytestmark = pytest.mark.django_db

PROCESS = "req.process"
REACH_CAP = "req.reach"
LIFECYCLE = {
    "initial": "new",
    "states": {
        "new": {"label": "r.new"},
        "accepted": {"label": "r.accepted"},
        "in_progress": {"label": "r.in_progress"},
        "closed": {"label": "r.closed", "finished": True},
        "rejected": {"label": "r.rejected", "finished": True},
    },
    "transitions": {
        "new": ["accepted", "in_progress", "closed", ["closed", "author"]],
        "accepted": ["in_progress", "closed", ["closed", "author"]],
        "in_progress": ["closed", ["closed", "author"]],
        "closed": [["in_progress", "author"], "in_progress"],
        "rejected": ["new"],
    },
    "transition_capability": PROCESS,
}
_PROCESSED = {"lifecycle": "request", "moderate_capability": PROCESS,
              "drafts": True, "author_unpublish": "initial", "author_delete": "initial"}
#: A tracked request whose author chooses who reads it.
REQUEST = {**_PROCESSED, "read": "post", "reach_default": "scope", "reach_change": "author", "audience": True,
           "notify_important": "posts.important"}
KINDS = {
    "request": REQUEST,
    "fixed": {**_PROCESSED, "read": "post"},
    "staffed": {**_PROCESSED, "read": "post", "reach_change": f"capability:{REACH_CAP}"},
    "both": {**_PROCESSED, "read": "post", "reach_change": ["author", f"capability:{REACH_CAP}"]},
    # The two 0.3.0 policies, with nothing new set.
    "memo": {"audience": True, "notify_important": "posts.important"},
    "ticket": {**_PROCESSED, "read": "author", "audience": True, "notify_important": "posts.important"},
}
STATUSES = ("published", "draft", "blocked", "unpublished", "deleted")
LIVE_STATUSES = ("draft", "pending_moderation", "published", "unpublished", "blocked")
CANARY = "CANARY-7f3a91"


@pytest.fixture
def town(settings, space, audience_fns, chat):
    resolver, recipients = audience_fns
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope",
        "KINDS": KINDS,
        "LIFECYCLES": {"request": LIFECYCLE},
    }
    t = SimpleNamespace(author=_user("author"), processor=_user("processor"), member=_user("member"),
                        stranger=_user("stranger"), outsider=_user("outsider"))
    space.add(t.author)
    space.add(t.processor, PROCESS, REACH_CAP)
    space.add(t.member)
    space.add(t.stranger)
    recipients.keys = {"zone:a"}
    recipients.everyone = {str(u.pk) for u in (t.author, t.processor, t.member, t.stranger)}
    resolver.membership = {str(t.member.pk): ["zone:a"]}
    t.recipients = recipients
    return t


def _post(t, kind="request", *, reach="", status="published", audience=(), **extra):
    lifecycle = KINDS[kind].get("lifecycle")
    post = make_post(t.author, kind=kind, reach=reach, status=status, audience=list(audience),
                     state="new" if lifecycle else "", **extra)
    audience_service.write_index(post, list(audience))
    return post


def _client(client_for, user):
    if user is None:
        from rest_framework.test import APIClient

        return APIClient()
    return client_for(user)


def _reads(client, post) -> bool:
    r = client.get(f"{V1}/posts/{post.pk}/")
    if r.status_code == 200:
        assert r.json()["id"] == post.pk
        return True
    assert r.status_code in (401, 403, 404), r.status_code
    return False


class TestRead:
    def test_reach_matrix(self, town, client_for):
        viewers = {"author": town.author, "processing side": town.processor, "plain member": town.stranger,
                   "non-member": town.outsider, "anonymous": None}
        wrong = []
        for reach in ("scope", "author", ""):
            for status in STATUSES:
                post = _post(town, reach=reach, status=status)
                for name, user in viewers.items():
                    expected = status != "deleted" and (
                        name in ("author", "processing side")
                        or (name == "plain member" and status == "published" and reach == "scope"))
                    if _reads(_client(client_for, user), post) != expected:
                        wrong.append((reach, status, name, expected))
        assert wrong == []

    def test_unstamped_row_is_private(self, town, client_for):
        post = _post(town, reach="")
        assert _reads(client_for(town.author), post) and _reads(client_for(town.processor), post)
        assert not _reads(client_for(town.stranger), post)
        assert post.pk not in ids(client_for(town.stranger).get(f"{V1}/posts/?kind=request"))
        assert client_for(town.author).get(f"{V1}/posts/{post.pk}/").json()["reach"] == "author"
        # The inversion: the same row stamped "scope" is read by the member.
        Post.objects.filter(pk=post.pk).update(reach="scope")
        assert _reads(client_for(town.stranger), post)
        assert post.pk in ids(client_for(town.stranger).get(f"{V1}/posts/?kind=request"))

    def test_list_and_read_agree(self, town, client_for):
        """Every fixture post, every viewer: listed iff the single read
        admits it. Audience and reach together."""
        posts = []
        for kind in ("request", "memo", "ticket"):
            for reach in (("scope", "author", "") if kind == "request" else ("", "scope")):
                for status in STATUSES:
                    for addressed in (((), ("zone:a",)) if KINDS[kind].get("audience") else ((),)):
                        posts.append(_post(town, kind, reach=reach, status=status, audience=addressed))
        assert len(posts) < 100
        query = f"{V1}/posts/?status={','.join(LIVE_STATUSES)}&expired=any&limit=100"
        seen_any = set()
        for user in (town.author, town.processor, town.member, town.stranger, town.outsider):
            client = client_for(user)
            r = client.get(query)
            listed = set(ids(r)) if r.status_code == 200 else set()
            assert r.status_code in (200, 403)
            readable = {p.pk for p in posts if _reads(client, p)}
            assert listed == readable, (user.username, listed ^ readable)
            seen_any |= listed
        # The comparison saw rows on both sides of every rule.
        member_reads = set(ids(client_for(town.member).get(query)))
        stranger_reads = set(ids(client_for(town.stranger).get(query)))
        assert member_reads - stranger_reads and stranger_reads and seen_any

    def test_subject_cards_and_readers_among_follow_reach(self, town):
        post = _post(town, reach="author", title=CANARY)
        everyone = [str(u.pk) for u in (town.author, town.processor, town.stranger, town.outsider)]
        assert readers_among(post, everyone) == [str(town.author.pk), str(town.processor.pk)]

        def card(user):
            return subject_cards({"keys": [str(post.pk)], "scope_key": "ws-1",
                                  "viewer_id": str(user.pk)})["cards"][str(post.pk)]

        assert card(town.stranger) == {"id": str(post.pk), "gone": True}
        assert card(town.author)["title"] == CANARY and card(town.processor)["title"] == CANARY
        post.reach = "scope"
        post.save(update_fields=["reach"])
        assert readers_among(post, everyone) == everyone[:3]
        assert card(town.stranger)["title"] == CANARY

    def test_subject_cards_without_a_viewer_fail_closed(self, town):
        private, unstamped, public = (_post(town, reach=r, title=CANARY) for r in ("author", "", "scope"))
        ticket, memo = _post(town, "ticket", title=CANARY), _post(town, "memo", title=CANARY)
        rows = (private, unstamped, public, ticket, memo)
        for extra in ({}, {"scope_key": "ws-1"}):
            cards = subject_cards({"keys": [str(p.pk) for p in rows], **extra})["cards"]
            assert [cards[str(p.pk)]["gone"] for p in rows] == [True, True, False, True, False], extra
        # The inversion: the same row opened to the scope gets its card.
        private.reach = "scope"
        private.save(update_fields=["reach"])
        assert subject_cards({"keys": [str(private.pk)]})["cards"][str(private.pk)]["title"] == CANARY

    def test_processing_side_reads_every_reach(self, town):
        from stapel_posts.kinds import get_kind

        kind = get_kind("request")
        assert sees_all_of_kind(request_for(town.processor), "ws-1", kind) is True
        assert sees_all_of_kind(request_for(town.stranger), "ws-1", kind) is False


def _routes():
    from stapel_posts.urls_v1 import urlpatterns

    for pattern in urlpatterns:
        assert isinstance(pattern, URLPattern)
        view = pattern.callback.view_class
        methods = [m for m in ("get", "post", "patch", "put", "delete") if hasattr(view, m)]
        yield str(pattern.pattern), pattern.name, methods


#: What each route is asked, as if the caller were allowed: a refusal must
#: come from the read rule, not from a malformed request.
_BODIES = {
    ("posts-list", "post"): {"kind": "request", "body": "hello"},
    ("posts-detail", "patch"): {"body": "rewritten"},
    ("posts-transition", "post"): {"to_state": "accepted"},
    ("posts-publication", "post"): {"to_status": "unpublished"},
    ("posts-reach", "post"): {"reach": "scope"},
    ("posts-assign", "post"): {"assignee_id": "__processor__"},
}
_QUERIES = {
    "posts-list": f"?status={','.join(LIVE_STATUSES)}&expired=any&q={CANARY}",
    "posts-audience": "?kind=request",
}


#: Every ``posts.*`` comm Function, as a plain scope member's side would ask
#: it. A Function registered here and not in this table fails the walk.
def _function_asks(post, member):
    return {
        "posts.subject_cards": [{"keys": [str(post.pk)]},
                                {"keys": [str(post.pk)], "scope_key": "ws-1"},
                                {"keys": [str(post.pk)], "scope_key": "ws-1", "viewer_id": str(member.pk)}],
    }


#: Functions that answer content by design, with why it is not a reader's door.
_CONTENT_BY_DESIGN = {
    # Called by the moderation module for its own reviewers: the post IS the
    # subject under review; no end user's request reaches it.
    "posts.moderation_content",
}


def _walk_functions(post, member) -> list[str]:
    from stapel_core.comm import call
    from stapel_core.comm.registry import function_registry

    names = [n for n in function_registry.names() if n.startswith("posts.")]
    asks = _function_asks(post, member)
    unclassified = sorted(set(names) - set(asks) - _CONTENT_BY_DESIGN)
    assert unclassified == [], f"classify these Functions in the walk: {unclassified}"
    assert set(asks) <= set(names)
    for name, payloads in asks.items():
        for payload in payloads:
            assert CANARY not in str(call(name, payload)), (name, payload)
    return names


def test_every_route_hides_a_private_post(town, client_for, captured_events):
    created = client_for(town.author).post(
        f"{V1}/posts/", {"kind": "request", "title": CANARY, "body": f"{CANARY} body", "reach": "author"},
        format="json")
    post = Post.objects.get(pk=created.json()["id"])
    before = Post.objects.values().get(pk=post.pk)
    member = client_for(town.stranger)
    walked = []
    for route, name, methods in _routes():
        path = route.replace("<int:post_id>", str(post.pk))
        assert "<" not in path, f"route {route!r} has a parameter this test cannot fill: classify it"
        for method in methods:
            body = dict(_BODIES.get((name, method), {}))
            if body.get("assignee_id") == "__processor__":
                body["assignee_id"] = str(town.processor.pk)
            url = f"{V1}/{path}{_QUERIES.get(name, '') if method == 'get' else ''}"
            r = getattr(member, method)(url, body, format="json") if body else getattr(member, method)(url)
            walked.append((method.upper(), route, r.status_code))
            if r.status_code in (401, 403, 404):
                continue
            assert r.status_code < 300, (method, route, r.status_code)
            assert CANARY not in r.content.decode(), (method, route)
    assert len(walked) >= 15 and any(route == "posts/<int:post_id>/reach/" for _, route, _ in walked)
    assert Post.objects.values().get(pk=post.pk) == before
    functions = _walk_functions(post, town.stranger)
    assert "posts.subject_cards" in functions
    # Facts on the bus carry identity, never content; the member's own
    # GDPR export carries only their posts.
    assert captured_events and all(CANARY not in str(e.payload) for e in captured_events)
    from stapel_posts.gdpr import PostsGDPRProvider

    assert CANARY not in str(PostsGDPRProvider().export(town.stranger.pk))
    # Inversion: the canary is there to be found by whoever may read it.
    author = client_for(town.author)
    assert CANARY in author.get(f"{V1}/posts/{post.pk}/").content.decode()
    assert author.post(f"{V1}/posts/{post.pk}/reach/", {"reach": "scope"}, format="json").status_code == 200
    assert CANARY in member.get(f"{V1}/posts/{post.pk}/").content.decode()
    assert CANARY in member.get(f"{V1}/posts/?q={CANARY}").content.decode()
    from stapel_core.comm import call

    assert call("posts.subject_cards", {"keys": [str(post.pk)]})["cards"][str(post.pk)]["title"] == CANARY


class TestWrites:
    def test_create_reach_defaults_and_errors(self, town, client_for, captured_events):
        client = client_for(town.author)

        def create(kind, **extra):
            return client.post(f"{V1}/posts/", {"kind": kind, "body": "x", **extra}, format="json")

        r = create("request")
        assert r.status_code == 201 and r.json()["reach"] == "scope"
        assert Post.objects.get(pk=r.json()["id"]).reach == "scope"
        r = create("request", reach="author")
        assert r.status_code == 201 and r.json()["reach"] == "author"
        assert Post.objects.get(pk=r.json()["id"]).reach == "author"
        # A kind that sets no reach_default: private by default.
        r = create("fixed")
        assert r.status_code == 201 and r.json()["reach"] == "author"
        r = create("request", reach="everyone")
        assert r.status_code == 400 and key(r) == "error.400.posts_reach_invalid"
        for kind in ("memo", "ticket", "post"):
            r = create(kind, reach="scope")
            assert r.status_code == 400 and key(r) == "error.400.posts_reach_not_allowed", kind
        r = create("memo")
        assert r.status_code == 201 and r.json()["reach"] == "scope" and r.json()["reach_editable"] is False
        assert Post.objects.get(pk=r.json()["id"]).reach == ""
        assert create("ticket").json()["reach"] == "author"
        created = [e.payload["reach"] for e in captured_events if e.event_type == "posts.post.created"]
        assert created == ["scope", "author", "author", "scope", "author"]

    def test_client_key_replay_keeps_reach(self, town, client_for, captured_events):
        client = client_for(town.author)
        first = client.post(f"{V1}/posts/", {"kind": "request", "body": "x", "reach": "author",
                                             "client_key": "k-1"}, format="json")
        again = client.post(f"{V1}/posts/", {"kind": "request", "body": "x", "reach": "scope",
                                             "client_key": "k-1"}, format="json")
        assert (first.status_code, again.status_code) == (201, 200)
        assert again.json()["replayed"] is True and again.json()["reach"] == "author"
        assert Post.objects.get(pk=first.json()["id"]).reach == "author"
        assert [e.event_type for e in captured_events].count("posts.post.created") == 1

    def test_set_reach_is_idempotent_and_audited(self, town, client_for, captured_events):
        post = _post(town, reach="author")
        stamp = Post.objects.get(pk=post.pk).updated_at
        client = client_for(town.author)

        def change(value):
            r = client.post(f"{V1}/posts/{post.pk}/reach/", {"reach": value}, format="json")
            assert r.status_code == 200 and r.json()["reach"] == value
            return r

        def rows():
            return list(PostStateChange.objects.filter(post=post, axis=HistoryAxis.REACH).order_by("id"))

        def emitted():
            return [e.payload for e in captured_events if e.event_type == "posts.post.reach_changed"]

        change("scope")
        assert len(rows()) == 1 and len(emitted()) == 1
        assert Post.objects.get(pk=post.pk).updated_at > stamp
        change("scope")
        assert len(rows()) == 1 and len(emitted()) == 1
        change("author")
        assert [(c.from_state, c.to_state, c.actor_id) for c in rows()] == [
            ("author", "scope", str(town.author.pk)), ("scope", "author", str(town.author.pk))]
        event = emitted()[0]
        assert event == {
            "post_id": str(post.pk), "scope_key": "ws-1", "kind": "request", "author_id": str(town.author.pk),
            "assignee_id": "", "from_reach": "author", "to_reach": "scope", "actor_id": str(town.author.pk),
            "change_id": str(rows()[0].pk)}
        assert len(emitted()) == 2

    def test_reach_rows_reach_every_reader_of_the_history(self, town, client_for):
        post = _post(town, reach="author")
        client_for(town.author).post(f"{V1}/posts/{post.pk}/reach/", {"reach": "scope"}, format="json")
        rows = client_for(town.stranger).get(f"{V1}/posts/{post.pk}/history/?axis=reach").json()
        assert [(r["axis"], r["from_state"]["name"], r["to_state"]["name"]) for r in rows] == [
            ("reach", "author", "scope")]
        everything = client_for(town.stranger).get(f"{V1}/posts/{post.pk}/history/").json()
        assert "reach" in {r["axis"] for r in everything}

    def test_reach_authority(self, town, client_for):
        expected = {  # kind -> (author may, processing side may)
            "fixed": (False, False),
            "request": (True, False),
            "staffed": (False, True),
            "both": (True, True),
        }
        for kind, (author_may, processor_may) in expected.items():
            for user, may in ((town.author, author_may), (town.processor, processor_may)):
                post = _post(town, kind, reach="author")
                client = client_for(user)
                assert client.get(f"{V1}/posts/{post.pk}/").json()["reach_editable"] is may, (kind, user)
                r = client.post(f"{V1}/posts/{post.pk}/reach/", {"reach": "scope"}, format="json")
                assert r.status_code == (200 if may else 403), (kind, user.username, r.status_code)
                if not may:
                    assert key(r) == "error.403.posts_forbidden"
                assert Post.objects.get(pk=post.pk).reach == ("scope" if may else "author")
        # A member who reads a public post still may not change it.
        post = _post(town, reach="scope")
        r = client_for(town.stranger).post(f"{V1}/posts/{post.pk}/reach/", {"reach": "author"}, format="json")
        assert r.status_code == 403
        r = client_for(town.author).post(f"{V1}/posts/{post.pk}/reach/", {"reach": "nobody"}, format="json")
        assert r.status_code == 400 and key(r) == "error.400.posts_reach_invalid"
        memo = _post(town, "memo")
        r = client_for(town.author).post(f"{V1}/posts/{memo.pk}/reach/", {"reach": "author"}, format="json")
        assert r.status_code == 400 and key(r) == "error.400.posts_reach_not_allowed"
        gone = _post(town, reach="author", status=ContentStatus.DELETED)
        r = client_for(town.author).post(f"{V1}/posts/{gone.pk}/reach/", {"reach": "scope"}, format="json")
        assert r.status_code == 404

    def test_kinds_answer_the_read_policy(self, town, client_for):
        kinds = {k["name"]: k for k in client_for(town.author).get(f"{V1}/posts/kinds/").json()}
        assert {n: (kinds[n]["read"], kinds[n]["reach_default"], kinds[n]["author_changes_reach"])
                for n in ("request", "fixed", "staffed", "both", "memo", "ticket", "post")} == {
            "request": ("post", "scope", True), "fixed": ("post", "author", False),
            "staffed": ("post", "author", False), "both": ("post", "author", True),
            "memo": ("scope", "scope", False), "ticket": ("author", "author", False),
            "post": ("scope", "scope", False)}


def test_important_private_post_announces_nobody(town, client_for, monkeypatch,
                                                  django_capture_on_commit_callbacks):
    sent = []
    monkeypatch.setattr(
        "stapel_core.notifications.publish.request_notification",
        lambda kind, **kw: sent.append(kw["user_id"]) or True,
    )
    client = client_for(town.author)
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post(f"{V1}/posts/", {"kind": "request", "body": "x", "important": True, "reach": "author"},
                        format="json")
    assert r.status_code == 201 and sent == []
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"{V1}/posts/", {"kind": "ticket", "body": "x", "important": True}, format="json")
    assert sent == []
    # The inversion: the same post with reach "scope" is announced.
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"{V1}/posts/", {"kind": "request", "body": "x", "important": True, "reach": "scope"},
                    format="json")
    assert sorted(sent) == sorted(str(u.pk) for u in (town.processor, town.member, town.stranger))


def test_scope_and_author_kinds_unchanged(town, client_for):
    """Kinds that set nothing new answer as in 0.3.0: the reach column is
    not read for them (a stamped value opens or closes nothing)."""
    viewers = {"author": town.author, "processing side": town.processor, "plain member": town.stranger}
    wrong = []
    for kind in ("memo", "ticket"):
        for stamped in ("", "scope", "author"):
            for status in STATUSES:
                post = _post(town, kind, reach=stamped, status=status)
                for name, user in viewers.items():
                    if status == "deleted":
                        expected = False
                    elif name == "author" or (name == "processing side" and kind == "ticket"):
                        expected = True
                    elif name == "processing side":
                        # memo: no lifecycle, no publish or moderate capability.
                        expected = status == "published"
                    else:
                        expected = status == "published" and kind == "memo"
                    if _reads(client_for(user), post) != expected:
                        wrong.append((kind, stamped, status, name, expected))
                    if expected:
                        body = client_for(user).get(f"{V1}/posts/{post.pk}/").json()
                        assert body["reach"] == ("scope" if kind == "memo" else "author")
                        assert body["reach_editable"] is False
    assert wrong == []
    from stapel_posts.kinds import get_kind

    for user in viewers.values():
        assert sees_all_of_kind(request_for(user), "ws-1", get_kind("memo")) is True
    assert sees_all_of_kind(request_for(town.stranger), "ws-1", get_kind("ticket")) is False
    assert sees_all_of_kind(request_for(town.processor), "ws-1", get_kind("ticket")) is True
