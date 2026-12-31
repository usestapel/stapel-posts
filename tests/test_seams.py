"""Discussion, subject cards, moderation, merge, GDPR and system checks."""
import pytest
from django.core import checks

from stapel_posts.actions import merge_users
from stapel_posts.functions import moderation_content, subject_cards
from stapel_posts.gdpr import erase_subject
from stapel_posts.models import ContentStatus, Post, PostStateChange

from .factories import make_post
from .helpers import V1, key

#: These refs name no upload: a host without a CDN stores them unasked.
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("without_cdn")]


class TestDiscussion:
    def test_opens_one_room_per_post(self, space, user, other_user, client_for, chat):
        space.add(user)
        space.add(other_user)
        post = make_post(user, title="Ремонт дороги")
        first = client_for(user).post(f"{V1}/posts/{post.pk}/discussion/")
        again = client_for(other_user).post(f"{V1}/posts/{post.pk}/discussion/")
        assert first.status_code == 200, first.content
        assert first.json() == {"conversation_id": "room-1", "created": True}
        assert again.json() == {"conversation_id": "room-1", "created": False}
        assert chat.calls[0] == {
            "scope_key": "ws-1", "subject_type": "post", "subject_key": str(post.pk),
            "title": "Ремонт дороги", "creator_id": str(user.pk),
        }

    def test_title_falls_back_to_the_text(self, space, user, client_for, chat):
        space.add(user)
        post = make_post(user, body="x" * 200)
        client_for(user).post(f"{V1}/posts/{post.pk}/discussion/")
        assert chat.calls[0]["title"] == "x" * 80

    def test_invisible_post_has_no_room(self, space, user, other_user, client_for, chat):
        space.add(other_user)
        post = make_post(user)
        assert client_for(other_user).post(f"{V1}/posts/9999/discussion/").status_code == 404
        assert client_for(user).post(f"{V1}/posts/{post.pk}/discussion/").status_code == 404
        assert chat.calls == []

    def test_kind_without_discussion(self, space, settings, user, client_for, chat):
        settings.STAPEL_POSTS["KINDS"] = {"quiet": {"discussion": False}}
        space.add(user)
        post = make_post(user, kind="quiet")
        assert client_for(user).post(f"{V1}/posts/{post.pk}/discussion/").status_code == 404

    def test_chat_down_is_a_503(self, space, user, client_for, chat):
        space.add(user)
        chat.fail = True
        post = make_post(user)
        r = client_for(user).post(f"{V1}/posts/{post.pk}/discussion/")
        assert r.status_code == 503 and key(r) == "error.503.posts_discussion_unavailable"

    def test_no_chat_installed_is_a_503(self, space, user, client_for):
        space.add(user)
        post = make_post(user)
        assert client_for(user).post(f"{V1}/posts/{post.pk}/discussion/").status_code == 503


def test_subject_cards_answer_every_key(user):
    live = make_post(user, title="Новость", images=["image/a", "image/b"], cover="image/b")
    gone = make_post(user, status=ContentStatus.DELETED)
    cards = subject_cards({"keys": [str(live.pk), str(gone.pk), "nope"]})["cards"]
    assert cards[str(live.pk)]["title"] == "Новость"
    assert cards[str(live.pk)]["cover"] == "image/b"
    assert cards[str(gone.pk)] == {"id": str(gone.pk), "gone": True}
    assert cards["nope"]["gone"] is True


def test_moderation_content_and_verdicts(user):
    from types import SimpleNamespace

    from stapel_posts.actions import handle_moderation_completed

    post = make_post(user, title="T", body="B", images=["image/a"])
    content = moderation_content({"target_key": str(post.pk)})
    assert content["text"] == "T\n\nB" and content["media"] == ["image/a"]
    with pytest.raises(LookupError):
        moderation_content({"post_id": "999"})

    def verdict(target_type, decision):
        handle_moderation_completed(SimpleNamespace(event_id="e", payload={
            "target_type": target_type, "target_key": str(post.pk), "decision": decision}))
        post.refresh_from_db()
        return post.status

    assert verdict("post", "rejected") == ContentStatus.PUBLISHED  # stapel-feed's type, not ours
    assert verdict("posts_post", "rejected") == ContentStatus.BLOCKED
    assert verdict("posts_post", "approved") == ContentStatus.PUBLISHED


def test_merge_and_erasure(user, other_user):
    post = make_post(user, kind="appeal", state="new")
    PostStateChange.objects.create(post=post, from_state="", to_state="new", actor_id=str(user.pk))
    theirs = make_post(other_user, kind="appeal", state="new")
    move = PostStateChange.objects.create(post=theirs, from_state="new", to_state="x", actor_id="guest-9")

    assert merge_users("guest-9", str(user.pk)) == {"posts": 0, "moves": 1, "assignments": 0}
    erase_subject("account", str(user.pk))
    assert not Post.objects.filter(pk=post.pk).exists()
    move.refresh_from_db()
    assert move.actor_id == "" and Post.objects.filter(pk=theirs.pk).exists()


def _ids(findings):
    return sorted({f.id for f in findings})


def test_checks_catch_broken_registries(settings):
    from stapel_posts import checks as c

    settings.STAPEL_POSTS = {
        "KINDS": {"bad": {"title": "maybe", "lifecycle": "missing"},
                  "hidden": {"read": "author"}},
        "LIFECYCLES": {"broken": {"initial": "x", "states": {"a": {"terminal": True}},
                                  "transitions": {"a": ["b"]}}},
        "MAX_IMAGES": 101,
    }
    assert _ids(c.check_kinds(None)) == ["stapel_posts.E001"]
    assert len(c.check_kinds(None)) == 3
    lifecycle = c.check_lifecycles(None)
    assert _ids(lifecycle) == ["stapel_posts.E002"] and len(lifecycle) == 3
    assert _ids(c.check_bounds(None)) == ["stapel_posts.E003"]


def test_checks_are_quiet_on_a_sound_config(settings):
    from stapel_posts import checks as c

    from .test_posts import APPEAL, LIFECYCLE

    settings.STAPEL_POSTS = {"KINDS": {"appeal": APPEAL}, "LIFECYCLES": {"appeal": LIFECYCLE}}
    assert c.check_kinds(None) == [] and c.check_lifecycles(None) == [] and c.check_bounds(None) == []


def test_scope_provider_must_be_a_provider(settings):
    from stapel_posts import checks as c

    settings.STAPEL_POSTS = {"SCOPE_PROVIDER": "builtins.object"}
    assert _ids(c.check_scope_provider(None)) == ["stapel_posts.E004"]


def test_discussion_warning(settings):
    from stapel_posts import checks as c

    assert _ids(c.check_discussion(None)) == ["stapel_posts.W001"]
    settings.STAPEL_POSTS = {"DISCUSSION_FUNCTION": ""}
    assert c.check_discussion(None) == []
    assert isinstance(checks.Warning("x"), checks.CheckMessage)


def test_checks_for_the_0_2_0_policy_keys(settings):
    from stapel_posts import checks as c

    settings.STAPEL_POSTS = {
        "KINDS": {"a": {"premoderation": True, "category_required": True, "audience": True}},
        "LIFECYCLES": {"l": {"initial": "x", "states": {"x": {}, "y": {}},
                             "transitions": {"x": [["y", "nobody"], {"to": "x", "actor": "author"},
                                                   {"to": "y", "actor": "author", "note": "maybe"}]}}},
        "SCOPE_PROVIDER": "stapel_posts.tests.fakes.SpaceScope",
    }
    kinds = c.check_kinds(None)
    assert _ids(kinds) == ["stapel_posts.E001"] and len(kinds) == 2
    assert _ids(c.check_audience(None)) == ["stapel_posts.E006"]
    lifecycle = c.check_lifecycles(None)
    assert _ids(lifecycle) == ["stapel_posts.E002"] and len(lifecycle) == 3
    assert sorted(m.id for m in c.check_assignment(None)) == ["stapel_posts.W003", "stapel_posts.W004"]


def test_seven_state_example_is_sound(settings):
    from stapel_posts import checks as c

    from .test_tracking import TICKET, TICKET_LIFECYCLE

    settings.STAPEL_POSTS = {"KINDS": {"ticket": TICKET}, "LIFECYCLES": {"ticket": TICKET_LIFECYCLE},
                             "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope"}
    assert c.check_kinds(None) == [] and c.check_lifecycles(None) == []
    assert c.check_assignment(None) == [] and c.check_audience(None) == []
