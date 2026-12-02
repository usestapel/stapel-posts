"""Kind seams: extra data on create and read, author-side publication
policy, and the reason behind a publication status."""
import pytest

from stapel_posts.models import ContentStatus, Post

from .factories import make_post
from .helpers import V1, key
from .test_tracking import TICKET, TICKET_LIFECYCLE, _user

pytestmark = pytest.mark.django_db

#: The host's own key (a host registers it; registering it here would leak
#: into this package's committed error reference).
HOST_KEY = "error.409.host_unit_taken"

#: What the host hook saw and wrote, keyed by post id (a stand-in for the
#: host's own table: rows written inside the create transaction).
HOST_ROWS: dict = {}
CALLS: list = []


def host_create_hook(*, post, kind, extra, request):
    from stapel_posts.hooks import HookRefused

    CALLS.append(post.pk)
    if extra.get("unit") == "taken":
        raise HookRefused(HOST_KEY, status=409, params={"unit": "taken"})
    if extra.get("unit") == "boom":
        raise RuntimeError("host bug")
    from django.contrib.auth import get_user_model

    # A real row in the same transaction: the rollback must take it too.
    get_user_model().objects.create_user(username=f"row-{post.pk}", email=f"r{post.pk}@example.com",
                                         password="x")
    HOST_ROWS[post.pk] = dict(extra)


def host_extra_reader(*, posts, request):
    CALLS.append(("read", len(posts)))
    return {p.pk: {"unit": HOST_ROWS[p.pk]["unit"]} for p in posts if p.pk in HOST_ROWS}


def failing_reader(*, posts, request):
    raise RuntimeError("host down")


def _hooks():
    from django.utils.module_loading import import_string

    return import_string("stapel_posts.tests.test_kind_seams.HOST_ROWS"), import_string(
        "stapel_posts.tests.test_kind_seams.CALLS")


REQUEST_KIND = {**TICKET, "extra": "required",
                "create_hook": "stapel_posts.tests.test_kind_seams.host_create_hook",
                "extra_reader": "stapel_posts.tests.test_kind_seams.host_extra_reader",
                "author_unpublish": "never", "author_delete": "initial"}


@pytest.fixture
def desk(settings, space):
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope",
        "KINDS": {"ticket": REQUEST_KIND},
        "LIFECYCLES": {"ticket": TICKET_LIFECYCLE},
        "DISCUSSION_FUNCTION": "",
    }
    rows, calls = _hooks()
    rows.clear()
    calls.clear()
    author, agent = _user("author"), _user("agent")
    space.add(author)
    space.add(agent, "ticket.process")
    return author, agent


def _create(client, **extra):
    return client.post(f"{V1}/posts/", {"kind": "ticket", "body": "Lamp", "category": "lights", **extra},
                       format="json")


class TestExtraOnCreate:
    def test_hook_runs_inside_the_transaction_and_reader_fills_extra(self, desk, client_for):
        author, agent = desk
        rows, calls = _hooks()
        r = _create(client_for(author), extra={"unit": "14"}, client_key="k1")
        assert r.status_code == 201, r.content
        pid = r.json()["id"]
        assert rows[pid] == {"unit": "14"} and r.json()["extra"] == {"unit": "14"}
        again = _create(client_for(author), extra={"unit": "14"}, client_key="k1")
        assert again.status_code == 200 and again.json()["replayed"] is True
        assert [c for c in calls if c == pid] == [pid]  # the replay ran no hook
        page = client_for(agent).get(f"{V1}/posts/?kind=ticket").json()["items"]
        assert page[0]["extra"] == {"unit": "14"}
        assert ("read", 1) in calls

    def test_refusal_rolls_back_everything(self, desk, client_for, captured_events):
        from django.contrib.auth import get_user_model

        author, _ = desk
        users = get_user_model().objects.count()
        r = _create(client_for(author), extra={"unit": "taken"})
        assert r.status_code == 409 and key(r) == HOST_KEY
        assert Post.objects.count() == 0 and get_user_model().objects.count() == users
        assert captured_events == []

    def test_host_failure_rolls_back(self, desk, client_for):
        author, _ = desk
        client = client_for(author)
        client.raise_request_exception = False
        r = _create(client, extra={"unit": "boom"})
        assert r.status_code == 500
        assert Post.objects.count() == 0

    def test_required_not_allowed_and_too_large(self, desk, client_for, settings):
        author, _ = desk
        r = _create(client_for(author))
        assert r.status_code == 400 and key(r) == "error.400.posts_extra_required"
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "EXTRA_MAX_BYTES": 20}
        r = _create(client_for(author), extra={"unit": "x" * 50})
        assert r.status_code == 400 and key(r) == "error.400.posts_extra_too_large"
        r = client_for(author).post(f"{V1}/posts/", {"kind": "post", "body": "x", "extra": {"a": 1}},
                                    format="json")
        assert r.status_code == 400 and key(r) == "error.400.posts_extra_not_allowed"
        assert Post.objects.count() == 0

    def test_failing_reader_degrades_to_null(self, desk, client_for, settings):
        author, _ = desk
        pid = _create(client_for(author), extra={"unit": "3"}).json()["id"]
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": {"ticket": {
            **REQUEST_KIND, "extra_reader": "stapel_posts.tests.test_kind_seams.failing_reader"}}}
        r = client_for(author).get(f"{V1}/posts/{pid}/")
        assert r.status_code == 200 and r.json()["extra"] is None

    def test_kinds_response_names_the_extra_policy(self, desk, client_for):
        author, _ = desk
        kinds = {k["name"]: k for k in client_for(author).get(f"{V1}/posts/kinds/").json()}
        assert kinds["ticket"]["extra"] == "required" and kinds["post"]["extra"] == "none"

    def test_checks(self, settings):
        from stapel_posts import checks as c

        settings.STAPEL_POSTS = {"KINDS": {
            "a": {"extra": "optional"},
            "b": {"extra": "sometimes", "author_delete": "later"},
            "c": {"create_hook": "no.such.hook", "extra_reader": 42},
        }}
        kinds = c.check_kinds(None)
        assert {f.id for f in kinds} == {"stapel_posts.E001"} and len(kinds) == 3
        hooks = c.check_hooks(None)
        assert {f.id for f in hooks} == {"stapel_posts.E007"} and len(hooks) == 2


class TestAuthorPolicy:
    def test_author_cannot_unpublish_and_deletes_only_while_initial(self, desk, client_for):
        author, agent = desk
        client = client_for(author)
        pid = _create(client, extra={"unit": "1"}).json()["id"]
        view = client.get(f"{V1}/posts/{pid}/").json()
        assert view["statuses"] == [] and view["deletable"] is True
        r = client.post(f"{V1}/posts/{pid}/publication/", {"to_status": "unpublished"}, format="json")
        assert r.status_code == 403
        client_for(agent).post(f"{V1}/posts/{pid}/transition/", {"to_state": "accepted"}, format="json")
        view = client.get(f"{V1}/posts/{pid}/").json()
        assert view["deletable"] is False
        assert client.delete(f"{V1}/posts/{pid}/").status_code == 403
        assert Post.objects.get(pk=pid).status == ContentStatus.PUBLISHED

    def test_default_policy_is_unchanged(self, space, user, client_for):
        space.add(user)
        post = make_post(user, status="published")
        view = client_for(user).get(f"{V1}/posts/{post.pk}/").json()
        assert view["statuses"] == ["unpublished"] and view["deletable"] is True

    def test_walk_offered_equals_accepted(self, desk, client_for):
        author, agent = desk
        actors = {"author": author, "agent": agent}
        for state in ("new", "accepted"):
            for status in (ContentStatus.PUBLISHED, ContentStatus.UNPUBLISHED):
                for name, actor in actors.items():
                    client = client_for(actor)
                    for target in (ContentStatus.PUBLISHED, ContentStatus.UNPUBLISHED):
                        if target == status:
                            continue
                        post = make_post(author, kind="ticket", state=state, status=status, category="lights")
                        got = client.get(f"{V1}/posts/{post.pk}/")
                        offered = got.json()["statuses"] if got.status_code == 200 else []
                        r = client.post(f"{V1}/posts/{post.pk}/publication/", {"to_status": target},
                                        format="json")
                        assert (r.status_code == 200) == (target in offered), (state, status, name, target)
                    post = make_post(author, kind="ticket", state=state, status=status, category="lights")
                    got = client.get(f"{V1}/posts/{post.pk}/")
                    deletable = got.status_code == 200 and got.json()["deletable"]
                    assert (client.delete(f"{V1}/posts/{post.pk}/").status_code == 204) == deletable


BOARD = {"write_capability": "notice.write", "publish_capability": "notice.publish",
         "premoderation": True, "drafts": True, "title": "required", "discussion": False}


class TestStatusReason:
    @pytest.fixture
    def board(self, settings, space):
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": {"notice": BOARD},
                                 "DISCUSSION_FUNCTION": ""}
        chief, editor, reader = _user("chief"), _user("editor"), _user("reader")
        space.add(chief, "notice.write", "notice.publish")
        space.add(editor, "notice.write")
        space.add(reader)
        return chief, editor, reader

    def _submit(self, client):
        pid = client.post(f"{V1}/posts/", {"kind": "notice", "title": "T", "body": "b",
                                           "status": "pending_moderation"}, format="json").json()["id"]
        return pid

    def _move(self, client, pid, to, note=""):
        r = client.post(f"{V1}/posts/{pid}/publication/", {"to_status": to, "note": note}, format="json")
        assert r.status_code == 200, r.content
        return r.json()

    def test_declined_taken_down_withdrawn_returned(self, board, client_for):
        chief, editor, reader = board
        pid = self._submit(client_for(editor))
        body = self._move(client_for(chief), pid, "unpublished", "Off topic")
        assert body["status_reason"] == "declined" and body["status_note"] == "Off topic"
        mine = client_for(editor).get(f"{V1}/posts/{pid}/").json()
        assert mine["status_reason"] == "declined" and mine["status_note"] == "Off topic"

        live = self._submit(client_for(editor))
        self._move(client_for(chief), live, "published")
        assert client_for(editor).get(f"{V1}/posts/{live}/").json()["status_reason"] is None
        body = self._move(client_for(chief), live, "unpublished", "Outdated")
        assert body["status_reason"] == "taken_down"

        back = self._submit(client_for(editor))
        assert self._move(client_for(chief), back, "draft", "Fix the date")["status_reason"] == "returned"

        own = self._submit(client_for(chief))
        self._move(client_for(chief), own, "published")
        assert self._move(client_for(chief), own, "unpublished")["status_reason"] == "withdrawn"

    def test_hidden_from_everyone_else(self, board, client_for):
        chief, editor, reader = board
        live = self._submit(client_for(editor))
        self._move(client_for(chief), live, "published")
        post = Post.objects.get(pk=live)
        from stapel_posts.services.publication import set_status

        set_status(post.pk, ContentStatus.BLOCKED)
        assert client_for(editor).get(f"{V1}/posts/{live}/").json()["status_reason"] == "blocked"
        set_status(post.pk, ContentStatus.PUBLISHED)
        seen = client_for(reader).get(f"{V1}/posts/{live}/").json()
        assert seen["status_reason"] is None and seen["status_note"] == ""
