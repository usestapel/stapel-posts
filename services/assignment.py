"""Assignment: who handles a post, with an append-only reassignment history.

Who may assign is the lifecycle's ``assign_capability`` (default: its
``transition_capability``). The assignee must hold ``assignee_capability``
(default: the assign capability) in the post's scope — asked of the scope
provider's ``member_holds``, since the assignee is not the caller.
"""
from __future__ import annotations

from stapel_core.comm import mutate_and_emit

from ..errors import ERR_400_ASSIGNEE_INVALID, ERR_400_NO_LIFECYCLE, ERR_503_ASSIGNEE_UNVERIFIABLE
from ..models import PostAssignment
from . import PostsError, events
from .access import forbidden, may_assign, require_writer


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
        lc = kind.lifecycle
        if lc is None:
            raise PostsError(400, ERR_400_NO_LIFECYCLE)
        if not may_assign(request, post.scope_key, kind):
            raise forbidden()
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


def assignments(request, post_id):
    from .posts import get_visible

    post, _ = get_visible(request, post_id)
    return PostAssignment.objects.filter(post=post).order_by("id")


__all__ = ["assign", "assignments"]
