"""Post services: reads, create, edit, delete, lifecycle moves.

Every entry point takes the request: the scope provider answers per
request, and its answers are remembered on it (``services.access``).
"""
from __future__ import annotations

import datetime
import re

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from stapel_core.comm import mutate_and_emit

from ..errors import (
    ERR_400_BODY_TOO_LONG,
    ERR_400_COVER_NOT_AN_IMAGE,
    ERR_400_EMPTY_POST,
    ERR_400_IMAGE_REF_INVALID,
    ERR_400_NO_LIFECYCLE,
    ERR_400_TITLE_NOT_ALLOWED,
    ERR_400_TITLE_REQUIRED,
    ERR_400_TOO_MANY_IMAGES,
    ERR_400_UNKNOWN_KIND,
    ERR_409_NOT_EDITABLE,
    ERR_409_TRANSITION_NOT_ALLOWED,
)
from ..kinds import Kind, UnknownKind, get_kind, kind_names
from ..models import IMAGE_REF_MAX_LENGTH, ContentStatus, Post, PostStateChange
from . import PostsError, events
from .access import (
    can_read_scope,
    can_see,
    forbidden,
    may_moderate,
    may_transition,
    may_write,
    not_found,
    require_writer,
    sees_all_of_kind,
    viewer_id,
)

#: An opaque CDN ref: ``<kind>/<hash>``.
IMAGE_REF = re.compile(r"^[a-z][a-z0-9_-]{0,31}/[A-Za-z0-9][A-Za-z0-9_.-]{0,200}$")


def kind_or_400(name: str) -> Kind:
    try:
        return get_kind(name)
    except UnknownKind as exc:
        raise PostsError(400, ERR_400_UNKNOWN_KIND) from exc


# ── Reads ─────────────────────────────────────────────────────────────────


def listing(request, *, kinds=None, state: str = "", mine: bool = False,
            overdue: bool | None = None) -> QuerySet:
    """Published posts of the caller's scope they may read, newest first.

    A ``read: author`` kind contributes only the caller's own posts unless
    they process or moderate that kind. Rows of a kind no longer registered
    are not listed.
    """
    scope_key = _resolve_scope(request)
    if not can_read_scope(request, scope_key):
        raise forbidden()
    viewer = viewer_id(request)
    names = [k for k in (kinds or kind_names()) if k in kind_names()]
    visible = Q(pk__in=[])
    for name in names:
        kind = get_kind(name)
        if sees_all_of_kind(request, scope_key, kind):
            visible |= Q(kind=name)
        elif viewer is not None:
            visible |= Q(kind=name, author_id=viewer)
    qs = Post.objects.filter(scope_key=scope_key, status=ContentStatus.PUBLISHED).filter(visible)
    if state:
        qs = qs.filter(state=state)
    if mine:
        qs = qs.filter(author_id=viewer or "")
    if overdue is not None:
        qs = _filter_overdue(qs, overdue)
    return qs


def _terminal_pairs() -> list[tuple[str, str]]:
    pairs = []
    for name in kind_names():
        lc = get_kind(name).lifecycle
        if lc:
            pairs += [(name, s) for s in lc.states if lc.is_terminal(s)]
    return pairs


def _filter_overdue(qs: QuerySet, overdue: bool) -> QuerySet:
    terminal = Q(pk__in=[])
    for kind, state in _terminal_pairs():
        terminal |= Q(kind=kind, state=state)
    late = Q(due_at__lt=timezone.now()) & ~terminal
    return qs.filter(late) if overdue else qs.exclude(late)


def is_overdue(post, kind: Kind, now: datetime.datetime | None = None) -> bool:
    if post.due_at is None or kind.lifecycle is None or kind.lifecycle.is_terminal(post.state):
        return False
    return post.due_at < (now or timezone.now())


def get_visible(request, post_id) -> tuple[Post, Kind]:
    post = Post.objects.filter(pk=post_id).first()
    if post is None:
        raise not_found()
    try:
        kind = get_kind(post.kind)
    except UnknownKind as exc:
        raise not_found() from exc
    if not can_see(request, post, kind):
        raise not_found()
    return post, kind


def history(request, post_id) -> QuerySet:
    post, _ = get_visible(request, post_id)
    return PostStateChange.objects.filter(post=post).order_by("id")


def _resolve_scope(request) -> str:
    from ..scope import get_scope_provider

    return str(get_scope_provider().resolve(request) or "")


# ── Validation ────────────────────────────────────────────────────────────


def clean_images(refs) -> list[str]:
    from ..conf import posts_settings

    refs = list(refs or [])
    limit = int(posts_settings.MAX_IMAGES)
    if len(refs) > limit:
        raise PostsError(400, ERR_400_TOO_MANY_IMAGES, {"max": limit})
    for ref in refs:
        if not isinstance(ref, str) or len(ref) > IMAGE_REF_MAX_LENGTH or not IMAGE_REF.match(ref):
            raise PostsError(400, ERR_400_IMAGE_REF_INVALID, {"ref": str(ref)[:64]})
    return list(dict.fromkeys(refs))


def _check_content(kind: Kind, title: str, body: str, images: list[str], cover: str) -> None:
    from ..conf import posts_settings

    limit = int(posts_settings.MAX_BODY_LENGTH)
    if len(body) > limit:
        raise PostsError(400, ERR_400_BODY_TOO_LONG, {"max": limit})
    if kind.title == "required" and not title:
        raise PostsError(400, ERR_400_TITLE_REQUIRED)
    if kind.title == "none" and title:
        raise PostsError(400, ERR_400_TITLE_NOT_ALLOWED)
    if not (title or body or images):
        raise PostsError(400, ERR_400_EMPTY_POST)
    if cover and cover not in images:
        raise PostsError(400, ERR_400_COVER_NOT_AN_IMAGE)


# ── Writes ────────────────────────────────────────────────────────────────


def create_post(request, *, kind: str, title: str = "", body: str = "", images=None,
                cover: str = "") -> Post:
    author = require_writer(request)
    policy = kind_or_400(kind)
    scope_key = _resolve_scope(request)
    if not may_write(request, scope_key, policy):
        raise forbidden()
    title, body = (title or "").strip(), body or ""
    refs = clean_images(images)
    cover = (cover or "").strip()
    _check_content(policy, title, body, refs, cover)
    lc = policy.lifecycle
    with mutate_and_emit() as emit:
        post = Post.objects.create(
            scope_key=scope_key, kind=policy.name, author_id=author, title=title, body=body,
            images=refs, cover=cover, state=lc.initial if lc else "",
        )
        if lc:
            PostStateChange.objects.create(post=post, from_state="", to_state=lc.initial, actor_id=author)
            post.state_changed_at = post.created_at
            if lc.due_hours:
                post.due_at = post.created_at + datetime.timedelta(hours=lc.due_hours)
            post.save(update_fields=["state_changed_at", "due_at"])
        emit(events.EVENT_POST_CREATED, events.post_created_payload(post), key=str(post.pk))
    return post


def author_may_edit(post, kind: Kind) -> bool:
    if post.status != ContentStatus.PUBLISHED or kind.author_edits == "never":
        return False
    if kind.author_edits == "initial":
        return kind.lifecycle is None or post.state == kind.lifecycle.initial
    return True


def _locked(request, post_id) -> tuple[Post, Kind]:
    post = Post.objects.select_for_update().filter(pk=post_id).first()
    if post is None:
        raise not_found()
    try:
        kind = get_kind(post.kind)
    except UnknownKind as exc:
        raise not_found() from exc
    if not can_see(request, post, kind):
        raise not_found()
    return post, kind


def update_post(request, post_id, *, title=None, body=None, images=None, cover=None) -> Post:
    actor = require_writer(request)
    with transaction.atomic():
        post, kind = _locked(request, post_id)
        is_author = actor == str(post.author_id)
        if not (is_author or may_moderate(request, post.scope_key, kind)):
            raise forbidden()
        if is_author and not author_may_edit(post, kind) and not may_moderate(request, post.scope_key, kind):
            raise PostsError(409, ERR_409_NOT_EDITABLE)
        new_title = post.title if title is None else (title or "").strip()
        new_body = post.body if body is None else (body or "")
        new_images = list(post.images or []) if images is None else clean_images(images)
        new_cover = post.cover if cover is None else (cover or "").strip()
        if images is not None and cover is None and new_cover not in new_images:
            new_cover = ""
        _check_content(kind, new_title, new_body, new_images, new_cover)
        post.title, post.body, post.images, post.cover = new_title, new_body, new_images, new_cover
        post.edited_at = timezone.now()
        post.save(update_fields=["title", "body", "images", "cover", "edited_at", "updated_at"])
    return post


def delete_post(request, post_id) -> None:
    """Soft delete by the author or a holder of the kind's moderate capability."""
    actor = require_writer(request)
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        if actor != str(post.author_id) and not may_moderate(request, post.scope_key, kind):
            raise forbidden()
        post.status = ContentStatus.DELETED
        post.save(update_fields=["status", "updated_at"])
        emit(events.EVENT_POST_DELETED, events.post_deleted_payload(post, actor), key=str(post.pk))


def transition(request, post_id, *, to_state: str, note: str = "") -> PostStateChange:
    """Move a post along its lifecycle; one history row per move."""
    actor = require_writer(request)
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        if kind.lifecycle is None:
            raise PostsError(400, ERR_400_NO_LIFECYCLE)
        if not may_transition(request, post.scope_key, kind):
            raise forbidden()
        if post.status != ContentStatus.PUBLISHED or to_state not in kind.lifecycle.allowed(post.state):
            raise PostsError(409, ERR_409_TRANSITION_NOT_ALLOWED,
                             {"from_state": post.state, "to_state": to_state})
        change = PostStateChange.objects.create(
            post=post, from_state=post.state, to_state=to_state, actor_id=actor,
            note=(note or "").strip(),
        )
        post.state = to_state
        post.state_changed_at = change.created_at
        post.save(update_fields=["state", "state_changed_at", "updated_at"])
        emit(events.EVENT_STATE_CHANGED, events.state_changed_payload(post, change), key=str(post.pk))
    if actor != str(post.author_id):
        events.notify_after_commit(kind.notify_state_change, post.author_id, {
            "post_id": str(post.pk),
            "title": post.title,
            "from_state": change.from_state,
            "to_state": change.to_state,
            "to_label": kind.lifecycle.label(change.to_state),
            "note": change.note,
            "post_url": events.post_url(post.pk),
        })
    return change


def set_status(post_id, status: str) -> Post | None:
    """Moderation: published <-> blocked. Deleted rows stay deleted."""
    with transaction.atomic():
        post = Post.objects.select_for_update().filter(pk=post_id).first()
        if post is None or post.status == ContentStatus.DELETED or post.status == status:
            return post
        post.status = status
        post.save(update_fields=["status", "updated_at"])
    return post


__all__ = [
    "IMAGE_REF", "author_may_edit", "clean_images", "create_post", "delete_post", "get_visible",
    "history", "is_overdue", "kind_or_400", "listing", "set_status", "transition", "update_post",
]
