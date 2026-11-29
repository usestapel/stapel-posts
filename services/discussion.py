"""A post's discussion: the chat room about it, asked for by name.

Nothing is stored on the post. ``DISCUSSION_FUNCTION`` (stapel-chat's
``chat.open_subject_room``) answers the ONE room per (scope, subject), so
asking again finds the same room. This module answers "may this person open
the discussion of that post"; the chat answers scope membership on every
read and write after it.
"""
from __future__ import annotations

import logging

from ..errors import ERR_503_DISCUSSION_UNAVAILABLE, ERR_404_POST_NOT_FOUND
from ..models import ContentStatus
from . import PostsError
from .access import require_writer
from .posts import get_visible

logger = logging.getLogger(__name__)

TITLE_FALLBACK_CHARS = 80


def open_discussion(request, post_id) -> dict:
    """``{conversation_id, created}`` of the post's room."""
    from stapel_core.comm import call, function_unreachable_reason

    from ..conf import posts_settings

    actor = require_writer(request)
    post, kind = get_visible(request, post_id)
    if not kind.discussion or post.status != ContentStatus.PUBLISHED:
        raise PostsError(404, ERR_404_POST_NOT_FOUND)
    name = str(posts_settings.DISCUSSION_FUNCTION or "")
    if not name or function_unreachable_reason(name):
        raise PostsError(503, ERR_503_DISCUSSION_UNAVAILABLE)
    payload = {
        "scope_key": post.scope_key,
        "subject_type": str(posts_settings.DISCUSSION_SUBJECT_TYPE),
        "subject_key": str(post.pk),
        "title": (post.title or post.body[:TITLE_FALLBACK_CHARS]).strip(),
        "creator_id": actor,
    }
    try:
        reply = call(name, payload)
    except Exception as exc:  # noqa: BLE001 — any provider failure is a 503
        logger.warning("posts: %s failed for post %s", name, post.pk, exc_info=True)
        raise PostsError(503, ERR_503_DISCUSSION_UNAVAILABLE) from exc
    if not isinstance(reply, dict) or not reply.get("conversation_id"):
        raise PostsError(503, ERR_503_DISCUSSION_UNAVAILABLE)
    return {"conversation_id": str(reply["conversation_id"]), "created": bool(reply.get("created"))}


__all__ = ["open_discussion"]
