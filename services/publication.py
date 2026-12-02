"""Publication moves: draft, premoderation, publish, unpublish — as data.

``MOVES`` is the whole table: ``(from, to) -> who``. ``who`` is one of

- ``author`` — the post's author;
- ``publisher`` — a holder of the kind's ``publish_capability`` (or of its
  ``moderate_capability``);
- ``own`` — the author when they may publish their own posts directly
  (``publish_capability`` held, or none declared), or a publisher;
- ``author_or_publisher``.

Every move writes a ``PostStateChange`` row with ``axis="status"`` and emits
``posts.post.status_changed``; a move into ``published`` also emits
``posts.post.published`` and, the first time only, announces an important
post to its audience. Moderation verdicts (``blocked``) come through
:func:`set_status`, never through this table.
"""
from __future__ import annotations

from django.utils import timezone
from stapel_core.comm import mutate_and_emit

from ..errors import ERR_409_STATUS_MOVE_NOT_ALLOWED
from ..models import ContentStatus, HistoryAxis, Post, PostStateChange
from . import PostsError, audience, events
from .access import forbidden, is_publisher, may_publish_own, require_writer

S = ContentStatus

MOVES: dict = {
    (S.DRAFT, S.PENDING_MODERATION): "author",
    (S.DRAFT, S.PUBLISHED): "own",
    (S.PENDING_MODERATION, S.PUBLISHED): "publisher",
    (S.PENDING_MODERATION, S.DRAFT): "author_or_publisher",
    (S.PENDING_MODERATION, S.UNPUBLISHED): "publisher",
    (S.PUBLISHED, S.UNPUBLISHED): "own",
    (S.UNPUBLISHED, S.PUBLISHED): "own",
}


def _may(request, post, kind, who: str) -> bool:
    from .access import viewer_id

    is_author = viewer_id(request) == str(post.author_id)
    if who == "author":
        return is_author
    if who == "publisher":
        return is_publisher(request, post.scope_key, kind)
    if who == "own":
        return (is_author and may_publish_own(request, post.scope_key, kind)) or is_publisher(
            request, post.scope_key, kind)
    return is_author or is_publisher(request, post.scope_key, kind)


def _applies(kind, from_status: str, to_status: str) -> bool:
    if to_status == S.PENDING_MODERATION and not kind.premoderation:
        return False
    if to_status == S.DRAFT and not kind.drafts:
        return False
    return (from_status, to_status) in MOVES


def allowed_statuses(request, post, kind) -> list[str]:
    """Statuses THIS caller may move ``post`` to — what :func:`move`
    accepts from them (a publication note is always optional)."""
    from .access import may_act

    if not may_act(request):
        return []
    return [
        to for (src, to), who in MOVES.items()
        if src == post.status and _applies(kind, src, to) and _may(request, post, kind, who)
    ]


def move(request, post_id, *, to_status: str, note: str = "") -> PostStateChange | None:
    """Move a post's publication status; ``None`` when it is already there."""
    from .posts import _locked, check_post_complete

    actor = require_writer(request)
    note = (note or "").strip()
    first = False
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        from_status = post.status
        if from_status == to_status:
            return None
        who = MOVES.get((from_status, to_status))
        if who is None or not _applies(kind, from_status, to_status):
            if not allowed_statuses(request, post, kind) and str(post.author_id) != actor:
                raise forbidden()
            raise PostsError(409, ERR_409_STATUS_MOVE_NOT_ALLOWED,
                             {"from_status": from_status, "to_status": to_status})
        if not _may(request, post, kind, who):
            raise forbidden()
        if to_status in (S.PUBLISHED, S.PENDING_MODERATION):
            check_post_complete(post, kind)
            if post.audience:
                audience.validate(kind, post.scope_key, post.audience)
        change = PostStateChange.objects.create(
            post=post, axis=HistoryAxis.STATUS, from_state=from_status, to_state=to_status,
            actor_id=actor, note=note,
        )
        post.status = to_status
        fields = ["status", "updated_at"]
        if to_status == S.PUBLISHED and post.published_at is None:
            post.published_at = timezone.now()
            fields.append("published_at")
            first = True
        post.save(update_fields=fields)
        emit(events.EVENT_STATUS_CHANGED, events.status_changed_payload(post, change), key=str(post.pk))
        if to_status == S.PUBLISHED:
            emit(events.EVENT_POST_PUBLISHED, events.published_payload(post, actor, first=first),
                 key=str(post.pk))
    if first:
        events.announce_important(post, kind, actor)
    if actor != str(post.author_id):
        events.notify_after_commit(kind.notify_state_change, post.author_id, {
            "post_id": str(post.pk),
            "title": post.title,
            "from_state": from_status,
            "to_state": to_status,
            "to_label": "",
            "note": note,
            "post_url": events.post_url(post.pk),
        })
    return change


def _status_before_block(post) -> str:
    """The status a blocked post had when it was blocked (``published``
    for a row with no recorded block)."""
    row = (PostStateChange.objects.filter(post=post, axis=HistoryAxis.STATUS, to_state=S.BLOCKED)
           .order_by("-id").first())
    before = row.from_state if row is not None else ""
    return before if before and before not in (S.BLOCKED, S.DELETED) else S.PUBLISHED


def set_status(post_id, status: str) -> Post | None:
    """Moderation verdicts: ``blocked``, or lifting a block (``published``
    asked), which returns the post to the status it had when blocked — a
    draft or a post awaiting review never goes live through a verdict.
    Deleted rows stay deleted. Writes a status history row (no actor)."""
    with mutate_and_emit() as emit:
        post = Post.objects.select_for_update().filter(pk=post_id).first()
        if post is None or post.status in (S.DELETED, status):
            return post
        if status == S.PUBLISHED:
            if post.status != S.BLOCKED:
                return post
            status = _status_before_block(post)
        change = PostStateChange.objects.create(
            post=post, axis=HistoryAxis.STATUS, from_state=post.status, to_state=status,
        )
        post.status = status
        post.save(update_fields=["status", "updated_at"])
        emit(events.EVENT_STATUS_CHANGED, events.status_changed_payload(post, change), key=str(post.pk))
    return post


__all__ = ["MOVES", "allowed_statuses", "move", "set_status"]
