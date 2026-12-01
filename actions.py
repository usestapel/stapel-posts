"""Action subscriptions of stapel-posts.

Handlers are idempotent: delivery is at-least-once.

- ``user.merged`` (stapel-auth) — a guest was folded into an account: their
  posts and history moves follow it.
- ``moderation.completed`` (stapel-moderation) — the verdict on a
  ``posts_post`` target: ``rejected`` hides it (status ``blocked``), an
  ``approved`` verdict on a blocked row returns it to the status it had
  when blocked (``published`` for a live post).
- ``user.deleted`` / ``gdpr.erasure.requested`` are answered by
  ``register_gdpr_owner`` (``apps.py``), not here.
"""
import json
import logging
from pathlib import Path

from django.db import transaction
from stapel_core.comm import on_action

logger = logging.getLogger(__name__)

_CONSUMES = Path(__file__).resolve().parent / "schemas" / "consumes"

#: The moderation target type this module owns (stapel-feed owns "post").
TARGET_POST = "posts_post"


def _schema(name: str) -> dict:
    return json.loads((_CONSUMES / f"{name}.json").read_text(encoding="utf-8"))


def merge_users(from_user_id: str, into_user_id: str) -> dict:
    from .models import Post, PostAssignment, PostStateChange

    with transaction.atomic():
        # A request retried across sign-in carries one client key under both
        # ids: the merged copy gives its key up instead of breaking the merge.
        taken = Post.objects.filter(author_id=into_user_id).exclude(client_key="").values_list(
            "kind", "client_key")
        for kind, client_key in taken:
            Post.objects.filter(author_id=from_user_id, kind=kind, client_key=client_key).update(client_key="")
        posts = Post.objects.filter(author_id=from_user_id).update(author_id=into_user_id)
        moves = PostStateChange.objects.filter(actor_id=from_user_id).update(actor_id=into_user_id)
        assigned = Post.objects.filter(assignee_id=from_user_id).update(assignee_id=into_user_id)
        for field in ("assignee_id", "previous_assignee_id", "actor_id"):
            assigned += PostAssignment.objects.filter(**{field: from_user_id}).update(**{field: into_user_id})
    return {"posts": posts, "moves": moves, "assignments": assigned}


@on_action("user.merged", schema=_schema("user.merged"))
def handle_user_merged(event):
    payload = event.payload or {}
    from_user_id = str(payload.get("from_user_id") or "")
    into_user_id = str(payload.get("into_user_id") or "")
    if not from_user_id or not into_user_id or from_user_id == into_user_id:
        return
    result = merge_users(from_user_id, into_user_id)
    if any(result.values()):
        logger.info("user.merged %s -> %s: %s", from_user_id, into_user_id, result)


@on_action("moderation.completed", schema=_schema("moderation.completed"))
def handle_moderation_completed(event):
    from .conf import posts_settings
    from .models import ContentStatus
    from .services import publication

    payload = event.payload or {}
    if payload.get("target_type") != (posts_settings.MODERATION_TARGET_TYPE or TARGET_POST):
        return
    key = str(payload.get("target_key") or "")
    decision = payload.get("decision")
    if not key.isdigit() or not decision:
        logger.warning("moderation.completed with unusable target %r: %s", key, event.event_id)
        return
    if decision == "rejected":
        status = ContentStatus.BLOCKED
    elif decision == "approved":
        status = ContentStatus.PUBLISHED
    else:
        return
    row = publication.set_status(int(key), status)
    if row is None:
        logger.warning("moderation.completed for unknown post %s", key)
