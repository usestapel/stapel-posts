"""Assignment: who handles a post, with an append-only reassignment history.

Who may assign is the lifecycle's ``assign_capability`` (default: its
``transition_capability``). The assignee must hold ``assignee_capability``
(default: the assign capability) in the post's scope — asked of the scope
provider's ``member_holds``, since the assignee is not the caller. The
candidates a client offers come from the provider's ``members_holding``
(:func:`candidates`). Only a published post is assigned: nobody but its
author and publishers could open anything else.
"""
from __future__ import annotations

from stapel_core.comm import mutate_and_emit

from ..errors import (
    ERR_400_ASSIGNEE_INVALID,
    ERR_400_NO_LIFECYCLE,
    ERR_409_NOT_ASSIGNABLE,
    ERR_503_ASSIGNEE_UNVERIFIABLE,
    ERR_503_ASSIGNEES_UNAVAILABLE,
)
from ..models import ContentStatus, PostAssignment
from . import PostsError, events
from .access import forbidden, may_act, may_assign, require_writer

#: ``GET posts/<id>/assignees/`` page bounds.
CANDIDATES_DEFAULT_LIMIT = 50
CANDIDATES_MAX_LIMIT = 200


def may_assign_post(request, post, kind) -> bool:
    """Exactly what :func:`assign` admits (``PostResponse.assignable``)."""
    return (bool(kind.lifecycle) and post.status == ContentStatus.PUBLISHED and may_act(request)
            and may_assign(request, post.scope_key, kind))


def _guard(request, post, kind) -> None:
    if kind.lifecycle is None:
        raise PostsError(400, ERR_400_NO_LIFECYCLE)
    if not may_assign(request, post.scope_key, kind):
        raise forbidden()
    if post.status != ContentStatus.PUBLISHED:
        raise PostsError(409, ERR_409_NOT_ASSIGNABLE)


def _assignee_ok(scope_key: str, user_id: str, capability: str) -> bool:
    from ..scope import get_scope_provider

    try:
        return bool(get_scope_provider().member_holds(scope_key, user_id, capability))
    except NotImplementedError as exc:
        raise PostsError(503, ERR_503_ASSIGNEE_UNVERIFIABLE) from exc


def assign(request, post_id, *, assignee_id: str, note: str = "") -> PostAssignment | None:
    """(Re)assign a post; ``""`` unassigns. ``None`` when nothing changes."""
    from .posts import _locked

    actor = require_writer(request)
    assignee_id = str(assignee_id or "").strip()
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        _guard(request, post, kind)
        lc = kind.lifecycle
        if assignee_id == post.assignee_id:
            return None
        if assignee_id and not _assignee_ok(post.scope_key, assignee_id, lc.assignee_capability):
            raise PostsError(400, ERR_400_ASSIGNEE_INVALID)
        row = PostAssignment.objects.create(
            post=post, assignee_id=assignee_id, previous_assignee_id=post.assignee_id,
            actor_id=actor, note=(note or "").strip(),
        )
        post.assignee_id = assignee_id
        post.save(update_fields=["assignee_id", "updated_at"])
        emit(events.EVENT_POST_ASSIGNED, events.assigned_payload(post, row), key=str(post.pk))
    if assignee_id and assignee_id != actor:
        events.notify_after_commit(kind.notify_assigned, assignee_id, {
            "post_id": str(post.pk),
            "title": post.title,
            "scope_seq": post.scope_seq,
            "note": row.note,
            "post_url": events.post_url(post.pk),
        })
    return row


def candidates(request, post_id, *, limit: int = CANDIDATES_DEFAULT_LIMIT) -> tuple[list[str], bool]:
    """``(user_ids, has_more)``: who THIS caller may assign the post to —
    holders of the lifecycle's ``assignee_capability`` in the post's scope,
    from the scope provider's ``members_holding``. The same guards as
    :func:`assign`; a provider without ``members_holding`` answers 503
    ``posts_assignees_unavailable`` (system check W004)."""
    from ..scope import get_scope_provider
    from .posts import get_visible

    require_writer(request)
    post, kind = get_visible(request, post_id)
    _guard(request, post, kind)
    limit = max(1, min(int(limit), CANDIDATES_MAX_LIMIT))
    try:
        raw = get_scope_provider().members_holding(post.scope_key, kind.lifecycle.assignee_capability,
                                                   limit + 1)
    except NotImplementedError as exc:
        raise PostsError(503, ERR_503_ASSIGNEES_UNAVAILABLE) from exc
    ids = list(dict.fromkeys(str(u) for u in (raw or []) if u not in (None, "")))
    return ids[:limit], len(ids) > limit


def assignments(request, post_id):
    from .posts import get_visible

    post, _ = get_visible(request, post_id)
    return PostAssignment.objects.filter(post=post).order_by("id")


__all__ = ["CANDIDATES_DEFAULT_LIMIT", "CANDIDATES_MAX_LIMIT", "assign", "assignments", "candidates",
           "may_assign_post"]
