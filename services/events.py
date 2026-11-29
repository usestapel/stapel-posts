"""Facts stapel-posts sends: bus emits and author notifications.

Emits go through the caller's ``mutate_and_emit`` emitter (key = post id),
so the outbox row commits with the mutation. Bodies never ride the bus —
identity and state only. Notifications are best-effort and leave after
commit.
"""
from __future__ import annotations

import logging

from django.db import transaction

logger = logging.getLogger(__name__)

EVENT_POST_CREATED = "posts.post.created"
EVENT_POST_DELETED = "posts.post.deleted"
EVENT_STATE_CHANGED = "posts.post.state_changed"


def post_created_payload(post) -> dict:
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "state": post.state,
    }


def post_deleted_payload(post, actor_id: str) -> dict:
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "actor_id": str(actor_id),
    }


def state_changed_payload(post, change) -> dict:
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "from_state": change.from_state,
        "to_state": change.to_state,
        "actor_id": change.actor_id,
        "change_id": str(change.pk),
    }


def post_url(post_id) -> str:
    from ..conf import posts_settings

    template = posts_settings.POST_URL_TEMPLATE or ""
    if not template:
        return ""
    try:
        return template.format(post_id=post_id)
    except (KeyError, IndexError, ValueError):
        logger.warning("POST_URL_TEMPLATE %r cannot be formatted", template)
        return ""


def notify_after_commit(notification_type: str, user_id: str, variables: dict) -> None:
    """Best-effort notification to ``user_id``, sent once the transaction commits."""
    from ..conf import posts_settings

    if not posts_settings.NOTIFY or not notification_type:
        return

    def _send():
        try:
            from stapel_core.notifications.publish import request_notification

            request_notification(
                notification_type,
                user_id=str(user_id),
                variables=variables,
                source_service="posts",
            )
        except Exception:
            logger.warning(
                "posts: %s notification to %s not sent", notification_type, user_id,
                exc_info=True,
            )

    transaction.on_commit(_send)


__all__ = [
    "EVENT_POST_CREATED", "EVENT_POST_DELETED", "EVENT_STATE_CHANGED", "notify_after_commit",
    "post_created_payload", "post_deleted_payload", "post_url", "state_changed_payload",
]
