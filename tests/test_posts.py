"""Posts: kinds, writing rights, content rules, visibility, edit and delete."""
import pytest

from stapel_posts.models import ContentStatus, Post

from .factories import make_post
from .helpers import V1, ids, key

#: These refs name no upload: a host without a CDN stores them unasked.
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("without_cdn")]

NEWS = {"write_capability": "posts.news.write", "moderate_capability": "posts.moderate",
        "title": "required"}
APPEAL = {"lifecycle": "appeal", "read": "author", "author_edits": "initial", "title": "required"}
LIFECYCLE = {
    "initial": "new",
    "states": {"new": {"label": "s.new"}, "in_progress": {"label": "s.wip"},
               "resolved": {"label": "s.done", "terminal": True}},
    "transitions": {"new": ["in_progress"], "in_progress": ["resolved"]},
    "transition_capability": "posts.appeal.process",
}


@pytest.fixture
def kinds(settings, space):
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "KINDS": {"news": NEWS, "appeal": APPEAL},
        "LIFECYCLES": {"appeal": LIFECYCLE},
        "DISCUSSION_FUNCTION": "",
    }
    return space


@pytest.fixture
def chairman(db):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username="chair", email="c@example.com", password="x")


class TestWriting:
    def test_member_writes_the_builtin_kind(self, kinds, user, client_for):
        kinds.add(user)
        r = client_for(user).post(f"{V1}/posts/", {"kind": "post", "body": "Привет, соседи"}, format="json")
        assert r.status_code == 201, r.content
        body = r.json()
        assert body["kind"] == "post" and body["scope_key"] == "ws-1"
        assert body["title"] == "" and body["state"] is None and body["cover"] is None

    def test_restricted_kind_needs_the_capability(self, kinds, user, chairman, client_for):
        kinds.add(user)
        kinds.add(chairman, "posts.news.write")
        payload = {"kind": "news", "title": "Отключение воды", "body": "В среду"}
        r = client_for(user).post(f"{V1}/posts/", payload, format="json")
        assert r.status_code == 403 and key(r) == "error.403.posts_forbidden"
        assert client_for(chairman).post(f"{V1}/posts/", payload, format="json").status_code == 201

    def test_outsider_writes_nothing(self, kinds, user, client_for):
        r = client_for(user).post(f"{V1}/posts/", {"kind": "post", "body": "x"}, format="json")
        assert r.status_code == 403

    def test_guest_session_is_walled(self, kinds, guest, client_for):
        kinds.add(guest)
        r = client_for(guest).post(f"{V1}/posts/", {"kind": "post", "body": "x"}, format="json")
        assert r.status_code == 403 and key(r) == "error.403.posts_write_requires_account"

    @pytest.mark.parametrize("payload,error", [
        ({"kind": "nope", "body": "x"}, "error.400.posts_unknown_kind"),
        ({"kind": "appeal", "body": "x"}, "error.400.posts_title_required"),
        ({"kind": "post"}, "error.400.posts_empty_post"),
        ({"kind": "post", "body": "x", "images": ["not a ref"]}, "error.400.posts_image_ref_invalid"),
        ({"kind": "post", "images": ["image/a"], "cover": "image/b"}, "error.400.posts_cover_not_an_image"),
    ])
    def test_content_rules(self, kinds, user, client_for, payload, error):
        kinds.add(user)
        r = client_for(user).post(f"{V1}/posts/", payload, format="json")
        assert r.status_code == 400 and key(r) == error

    def test_title_none_policy(self, kinds, settings, user, client_for):
        settings.STAPEL_POSTS["KINDS"]["note"] = {"title": "none"}
        kinds.add(user)
        r = client_for(user).post(f"{V1}/posts/", {"kind": "note", "title": "t", "body": "x"}, format="json")
        assert key(r) == "error.400.posts_title_not_allowed"

    def test_too_many_images(self, kinds, settings, user, client_for):
        settings.STAPEL_POSTS["MAX_IMAGES"] = 1
        kinds.add(user)
        r = client_for(user).post(f"{V1}/posts/", {"kind": "post", "images": ["image/a", "image/b"]},
                                  format="json")
        assert key(r) == "error.400.posts_too_many_images"

    def test_images_only_with_cover(self, kinds, user, client_for):
        kinds.add(user)
        r = client_for(user).post(
            f"{V1}/posts/", {"kind": "post", "images": ["image/a", "image/b"], "cover": "image/b"},
            format="json",
        )
        assert r.status_code == 201
        body = r.json()
        assert [i["ref"] for i in body["images"]] == ["image/a", "image/b"]
        assert body["cover"]["ref"] == "image/b"

    def test_created_is_announced(self, kinds, user, client_for, captured_events):
        kinds.add(user)
        client_for(user).post(f"{V1}/posts/", {"kind": "post", "body": "x"}, format="json")
        assert [(e.event_type, e.payload["kind"]) for e in captured_events] == [
            ("posts.post.created", "post"), ("posts.post.published", "post")]


class TestReading:
    def test_list_is_the_scope_newest_first(self, kinds, user, other_user, client_for):
        kinds.add(user)
        a = make_post(other_user)
        b = make_post(user)
        make_post(user, scope_key="ws-2")
        make_post(user, status=ContentStatus.DELETED)
        assert ids(client_for(user).get(f"{V1}/posts/")) == [b.pk, a.pk]

    def test_outsider_cannot_list_or_open(self, kinds, user, other_user, client_for):
        post = make_post(other_user)
        client = client_for(user)
        assert client.get(f"{V1}/posts/").status_code == 403
        assert client.get(f"{V1}/posts/{post.pk}/").status_code == 404

    def test_kind_filter(self, kinds, user, client_for):
        kinds.add(user)
        news = make_post(user, kind="news", title="n")
        make_post(user)
        assert ids(client_for(user).get(f"{V1}/posts/?kind=news")) == [news.pk]

    def test_author_only_kind(self, kinds, user, other_user, chairman, client_for):
        kinds.add(user)
        kinds.add(other_user)
        kinds.add(chairman, "posts.appeal.process")
        mine = make_post(user, kind="appeal", title="Яма", state="new")
        theirs = make_post(other_user, kind="appeal", title="Фонарь", state="new")
        assert ids(client_for(user).get(f"{V1}/posts/?kind=appeal")) == [mine.pk]
        assert client_for(user).get(f"{V1}/posts/{theirs.pk}/").status_code == 404
        assert ids(client_for(chairman).get(f"{V1}/posts/?kind=appeal")) == [theirs.pk, mine.pk]

    def test_blocked_post_is_the_authors_alone(self, kinds, user, other_user, client_for):
        kinds.add(user)
        kinds.add(other_user)
        post = make_post(user, status=ContentStatus.BLOCKED)
        assert client_for(user).get(f"{V1}/posts/{post.pk}/").status_code == 200
        assert client_for(other_user).get(f"{V1}/posts/{post.pk}/").status_code == 404

    def test_unregistered_kind_rows_are_not_served(self, kinds, user, client_for):
        kinds.add(user)
        ghost = make_post(user, kind="removed")
        assert ids(client_for(user).get(f"{V1}/posts/")) == []
        assert client_for(user).get(f"{V1}/posts/{ghost.pk}/").status_code == 404

    def test_cards_and_media_are_batched(self, kinds, user, other_user, client_for, cards):
        kinds.add(user)
        cards.names[str(user.pk)] = "Алиса"
        make_post(user)
        make_post(other_user)
        r = client_for(user).get(f"{V1}/posts/")
        assert len(cards.calls) == 1
        authors = {i["author_id"]: i["author"] for i in r.json()["items"]}
        assert authors[str(user.pk)]["display_name"] == "Алиса"
        assert authors[str(other_user.pk)] is None


class TestEditAndDelete:
    def test_author_edits(self, kinds, user, client_for):
        kinds.add(user)
        post = make_post(user, images=["image/a"], cover="image/a")
        r = client_for(user).patch(f"{V1}/posts/{post.pk}/", {"body": "new", "images": ["image/b"]},
                                   format="json")
        assert r.status_code == 200
        post.refresh_from_db()
        assert post.body == "new" and post.cover == "" and post.edited_at is not None

    def test_stranger_cannot_edit_or_delete(self, kinds, user, other_user, client_for):
        kinds.add(user)
        kinds.add(other_user)
        post = make_post(user)
        client = client_for(other_user)
        assert client.patch(f"{V1}/posts/{post.pk}/", {"body": "x"}, format="json").status_code == 403
        assert client.delete(f"{V1}/posts/{post.pk}/").status_code == 403

    def test_moderator_deletes_news(self, kinds, user, chairman, client_for, captured_events):
        kinds.add(user, "posts.moderate")
        kinds.add(chairman, "posts.news.write")
        post = make_post(chairman, kind="news", title="t")
        assert client_for(user).delete(f"{V1}/posts/{post.pk}/").status_code == 204
        assert Post.objects.get(pk=post.pk).status == ContentStatus.DELETED
        assert captured_events[-1].payload["actor_id"] == str(user.pk)

    def test_appeal_is_editable_only_in_its_initial_state(self, kinds, user, client_for):
        kinds.add(user)
        post = make_post(user, kind="appeal", title="t", state="new")
        client = client_for(user)
        assert client.get(f"{V1}/posts/{post.pk}/").json()["editable"] is True
        assert client.patch(f"{V1}/posts/{post.pk}/", {"body": "more"}, format="json").status_code == 200
        Post.objects.filter(pk=post.pk).update(state="in_progress")
        r = client.patch(f"{V1}/posts/{post.pk}/", {"body": "late"}, format="json")
        assert r.status_code == 409 and key(r) == "error.409.posts_not_editable"
