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
EVENT_STATUS_CHANGED = "posts.post.status_changed"
EVENT_POST_PUBLISHED = "posts.post.published"
EVENT_POST_ASSIGNED = "posts.post.assigned"
EVENT_REACH_CHANGED = "posts.post.reach_changed"
#: ``posts.post.state_changed`` ``via``: what moved the post.
VIA_TRANSITION = "transition"
VIA_ASSIGN = "assign"


def _reach(post) -> str:
    """Who reads ``post`` now, ``scope`` or ``author``: the effective value;
    ``author`` for a kind no longer registered (nobody reads it)."""
    from ..kinds import UnknownKind, get_kind
    from .access import REACH_AUTHOR, effective_reach

    try:
        return effective_reach(post, get_kind(post.kind))
    except UnknownKind:
        return REACH_AUTHOR


def post_created_payload(post, reach: str | None = None) -> dict:
    """``reach``: who reads it, ``scope`` or ``author`` (the effective
    value); worked out from the post's kind when not given."""
    if reach is None:
        reach = _reach(post)
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "state": post.state,
        "status": post.status,
        "category": post.category,
        "scope_seq": post.scope_seq,
        "reach": reach,
    }


def post_deleted_payload(post, actor_id: str) -> dict:
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "actor_id": str(actor_id),
    }


def state_changed_payload(post, change, *, via: str = VIA_TRANSITION, assignment_id=None) -> dict:
    """``via``: ``transition`` or ``assign`` (an ``assign_moves`` move, with
    the assignment's id)."""
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "from_state": change.from_state,
        "to_state": change.to_state,
        "actor_id": change.actor_id,
        "change_id": str(change.pk),
        "assignee_id": post.assignee_id,
        "via": via,
        "assignment_id": str(assignment_id) if assignment_id is not None else None,
        "reach": _reach(post),
    }


def reach_changed_payload(post, change) -> dict:
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "assignee_id": post.assignee_id,
        "from_reach": change.from_state,
        "to_reach": change.to_state,
        "actor_id": change.actor_id,
        "change_id": str(change.pk),
    }


def status_changed_payload(post, change) -> dict:
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "from_status": change.from_state,
        "to_status": change.to_state,
        "actor_id": change.actor_id,
        "change_id": str(change.pk),
        "reach": _reach(post),
    }


def published_payload(post, actor_id: str, *, first: bool) -> dict:
    """``first``: the post's first publication (republishing is not).
    ``reach``: the effective value; ``author`` means the scope may not read
    it, so a subscriber that fans out filters through ``readers_among``."""
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "actor_id": str(actor_id),
        "category": post.category,
        "important": bool(post.important),
        "audience": list(post.audience or []),
        "published_at": post.published_at.isoformat() if post.published_at else "",
        "first": bool(first),
        "reach": _reach(post),
    }


def assigned_payload(post, row, state_change=None) -> dict:
    """``state_change_id``: the ``assign_moves`` move this assignment made,
    or null."""
    return {
        "post_id": str(post.pk),
        "scope_key": post.scope_key,
        "kind": post.kind,
        "author_id": str(post.author_id),
        "assignee_id": row.assignee_id,
        "previous_assignee_id": row.previous_assignee_id,
        "actor_id": row.actor_id,
        "assignment_id": str(row.pk),
        "state_change_id": str(state_change.pk) if state_change is not None else None,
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


def announce_important(post, kind, actor_id: str) -> None:
    """After commit: the kind's ``notify_important`` to every recipient of an
    important post's audience (``AUDIENCE_RECIPIENTS``), the actor excepted.
    A post whose reach is ``author`` announces to nobody.

    Called on the FIRST publication only, so a replay or a republish sends
    nothing; ``dedup_key`` per (post, user) guards a redelivered request.
    Best-effort: a failing recipients lookup or bus is logged, the post
    stays published (delivery is the notifications module's).
    """
    from ..conf import posts_settings
    from .access import REACH_AUTHOR, effective_reach

    if not (post.important and kind.notify_important and posts_settings.NOTIFY):
        return
    if effective_reach(post, kind) == REACH_AUTHOR:
        return

    def _send():
        from .audience import recipients

        try:
            user_ids = recipients(post.scope_key, list(post.audience or []), count_only=False)["user_ids"]
        except Exception:
            logger.warning("posts: recipients of important post %s unavailable", post.pk, exc_info=True)
            return
        from stapel_core.notifications.publish import request_notification

        variables = {
            "post_id": str(post.pk),
            "title": post.title,
            "category": post.category,
            "post_url": post_url(post.pk),
        }
        sent = 0
        for user_id in user_ids:
            if user_id == str(actor_id):
                continue
            try:
                request_notification(
                    kind.notify_important, user_id=user_id, variables=variables,
                    source_service="posts", dedup_key=f"posts.important.{post.pk}.{user_id}",
                )
                sent += 1
            except Exception:
                logger.warning("posts: important notice for %s to %s not sent", post.pk, user_id,
                               exc_info=True)
        logger.info("posts: important post %s announced to %d of %d", post.pk, sent, len(user_ids))

    transaction.on_commit(_send)


__all__ = [
    "EVENT_POST_ASSIGNED", "EVENT_POST_CREATED", "EVENT_POST_DELETED", "EVENT_POST_PUBLISHED",
    "EVENT_REACH_CHANGED", "EVENT_STATE_CHANGED", "EVENT_STATUS_CHANGED", "VIA_ASSIGN", "VIA_TRANSITION",
    "announce_important", "assigned_payload", "notify_after_commit", "post_created_payload",
    "post_deleted_payload", "post_url", "published_payload", "reach_changed_payload",
    "state_changed_payload", "status_changed_payload",
]
