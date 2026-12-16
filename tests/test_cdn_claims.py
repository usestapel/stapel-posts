"""Post media is claimed, so the CDN's unclaimed-upload sweep never reaps it.

Every test drives the module's own public path (HTTP, the GDPR hook, the
user-merge handler) against the real CDN sweep a TTL plus an hour ahead
(``stapel_cdn.testing.sweep_survival``). Before 0.3.0 nothing registered
``Post.images`` / ``Post.cover``, so every photo was destroyed 48 h after upload.
"""
import pytest

from stapel_posts.models import ContentStatus, Post

from .helpers import V1
from .test_lifecycle import appeals, processor  # noqa: F401  (fixtures)
from .test_posts import kinds  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture
def chairman(db):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(username="chair", email="c@example.com", password="x")


def _create(client, **payload):
    r = client.post(f"{V1}/posts/", payload, format="json")
    assert r.status_code == 201, r.content
    return r.json()["id"]


def _holders(ref):
    from stapel_cdn.models import Image

    return Image.objects.get(file_hash=ref.split("/")[1]).refs


def test_the_claim_key_is_frozen():
    """Hosts that patched the defect already hold claims under this key."""
    from stapel_core.django.cdn.claims import claim_key, claim_refs

    post = Post(pk=41, author_id="1", kind="post", images=[f"post/{'a' * 64}"], cover=f"post/{'a' * 64}")
    assert claim_key(post) == ("posts", "post", "41")
    assert claim_refs(post) == {f"post/{'a' * 64}"}
    post.status = ContentStatus.DELETED
    assert claim_refs(post) == frozenset()


def test_news_post_media_survives_sweep(kinds, chairman, client_for):  # noqa: F811
    from stapel_cdn.testing import sweep_survival

    kinds.add(chairman, "posts.news.write", "posts.moderate")
    client = client_for(chairman)
    with sweep_survival() as media:
        first, second = media.upload_image(chairman, kind="post"), media.upload_image(chairman, kind="post")
        post_id = _create(client, kind="news", title="Water off", body="Wednesday",
                          images=[first, second], cover=first)
        media.assert_survives(first)
        media.assert_survives(second)
        assert _holders(first) == [f"posts/post/{post_id}"]

        # unpublished / blocked / draft posts keep their media
        for status in (ContentStatus.UNPUBLISHED, ContentStatus.BLOCKED, ContentStatus.DRAFT):
            post = Post.objects.get(pk=post_id)
            post.status = status
            post.save(update_fields=["status", "updated_at"])
            media.assert_survives(first)
        post = Post.objects.get(pk=post_id)
        post.status = ContentStatus.PUBLISHED
        post.save(update_fields=["status", "updated_at"])

        # deleting releases both
        assert client.delete(f"{V1}/posts/{post_id}/").status_code == 204
        media.assert_reaped(first)
        assert media.resolve(second) is None


def test_appeal_media_survives_sweep_and_a_replaced_photo_is_released(appeals, user, processor, client_for):  # noqa: F811
    from stapel_cdn.testing import sweep_survival

    appeals.add(user)
    appeals.add(processor, "posts.appeal.process")
    client = client_for(user)
    with sweep_survival() as media:
        old, kept = media.upload_image(user, kind="post"), media.upload_image(user, kind="post")
        post_id = _create(client, kind="appeal", title="Pothole", body="At house 12",
                          images=[old, kept], cover=kept)
        media.assert_survives(old)
        media.assert_survives(kept)

        # the author swaps one photo (uploaded now: an earlier sweep would reap it unclaimed)
        # (the old one is released, the new one claimed)
        new = media.upload_image(user, kind="post")
        r = client.patch(f"{V1}/posts/{post_id}/", {"images": [new, kept]}, format="json")
        assert r.status_code == 200, r.content
        media.assert_reaped(old)
        media.assert_survives(new)
        media.assert_survives(kept)
        assert _holders(new) == [f"posts/post/{post_id}"]

        # a lifecycle move writes state only; the claim stands
        r = client_for(processor).post(f"{V1}/posts/{post_id}/transition/", {"to_state": "in_progress"}, format="json")
        assert r.status_code == 200, r.content
        media.assert_survives(kept)

        assert client.delete(f"{V1}/posts/{post_id}/").status_code == 204
        media.assert_reaped(new)
        assert media.resolve(kept) is None


def test_author_merge_keeps_the_claim(kinds, user, other_user, client_for):  # noqa: F811
    from stapel_cdn.testing import sweep_survival
    from stapel_posts.actions import merge_users

    kinds.add(user)
    with sweep_survival() as media:
        ref = media.upload_image(user, kind="post")
        post_id = _create(client_for(user), kind="post", body="hi", images=[ref])
        assert merge_users(str(user.pk), str(other_user.pk))["posts"] == 1
        media.assert_survives(ref)
        assert Post.objects.get(pk=post_id).author_id == str(other_user.pk)
        assert _holders(ref) == [f"posts/post/{post_id}"]


def test_gdpr_erasure_releases_the_media(kinds, user, client_for):  # noqa: F811
    from stapel_cdn.testing import sweep_survival
    from stapel_posts.gdpr import erase_subject

    kinds.add(user)
    with sweep_survival() as media:
        ref = media.upload_image(user, kind="post")
        _create(client_for(user), kind="post", body="hi", images=[ref], cover=ref)
        media.assert_survives(ref)
        assert erase_subject("account", str(user.pk))["rows_deleted"] >= 1
        media.assert_reaped(ref)


def test_the_migration_changes_no_column():
    """0004 only re-types the two columns as ref fields; the DB type is the same."""
    from importlib import import_module

    ops = import_module("stapel_posts.migrations.0004_cdn_ref_fields").Migration.operations
    assert [(type(o).__name__, o.name) for o in ops] == [("AlterField", "cover"), ("AlterField", "images")]
