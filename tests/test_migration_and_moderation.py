"""0.1.0 rows survive 0.2.0, and the moderation target registers itself."""
import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from .siblings import requires


@pytest.mark.django_db(transaction=True)
def test_0_1_0_rows_migrate():
    executor = MigrationExecutor(connection)
    executor.migrate([("posts", "0001_initial")])
    old = executor.loader.project_state([("posts", "0001_initial")]).apps
    OldPost = old.get_model("posts", "Post")
    a = OldPost.objects.create(scope_key="s", kind="appeal", author_id="1", body="a", status="published")
    b = OldPost.objects.create(scope_key="s", kind="appeal", author_id="1", body="b", status="blocked")
    c = OldPost.objects.create(scope_key="s", kind="post", author_id="1", body="c", status="deleted")
    d = OldPost.objects.create(scope_key="s", kind="appeal", author_id="1", body="d", status="published")

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate([("posts", "0003_backfill_published_at_scope_seq")])
    new = executor.loader.project_state([("posts", "0003_backfill_published_at_scope_seq")]).apps
    Post = new.get_model("posts", "Post")
    Counter = new.get_model("posts", "PostCounter")
    rows = {p.pk: p for p in Post.objects.all()}
    assert rows[a.pk].status == "published" and rows[a.pk].published_at == rows[a.pk].created_at
    assert rows[b.pk].published_at is not None and rows[c.pk].published_at is None
    assert [rows[x.pk].scope_seq for x in (a, b, d)] == [1, 2, 3] and rows[c.pk].scope_seq == 1
    assert Counter.objects.get(scope_key="s", kind="appeal").value == 3
    assert rows[a.pk].audience == [] and rows[a.pk].important is False

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


requires_moderation = requires("stapel_moderation")


@pytest.fixture
def clean_moderation_registry():
    from stapel_moderation.registry import reset_registries

    reset_registries()
    yield
    reset_registries()


@requires_moderation
def test_registers_the_target_when_nobody_did(clean_moderation_registry):
    from stapel_moderation.registry import get_target_types

    from stapel_posts.moderation import TARGET_POLICY, register_moderation_target

    assert register_moderation_target() is True
    policy = get_target_types()["posts_post"]
    assert policy["content_function"] == "posts.moderation_content"
    assert policy["id_field"] == "post_id" and policy["reasons"] == TARGET_POLICY["reasons"]
    assert register_moderation_target() is False


@requires_moderation
def test_the_host_declaration_wins(clean_moderation_registry):
    from stapel_moderation.registry import get_target_types, register_target_type

    from stapel_posts.moderation import register_moderation_target

    register_target_type("posts_post", {"content_function": "host.read", "reasons": ["spam"]})
    assert register_moderation_target() is False
    assert get_target_types()["posts_post"]["content_function"] == "host.read"


def test_registration_can_be_switched_off(settings):
    from stapel_posts.moderation import register_moderation_target

    settings.STAPEL_POSTS = {"MODERATION_TARGET_TYPE": ""}
    assert register_moderation_target() is False


@pytest.mark.django_db
def test_verdicts_write_status_history(user):
    from stapel_posts.actions import handle_moderation_completed
    from stapel_posts.models import PostStateChange

    from .factories import make_post

    post = make_post(user)

    class Event:
        event_id = "e1"
        payload = {"target_type": "posts_post", "target_key": str(post.pk), "decision": "rejected"}

    handle_moderation_completed(Event)
    post.refresh_from_db()
    assert post.status == "blocked"
    row = PostStateChange.objects.get(post=post, axis="status")
    assert (row.from_state, row.to_state, row.actor_id) == ("published", "blocked", "")
