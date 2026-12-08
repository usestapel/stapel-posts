"""Host seams of a kind: extra data on create, extra data on read.

Two kind policy keys, each a dotted path or a callable (``""`` = none):

``create_hook``
    ``hook(*, post, kind, extra, request) -> None`` — INSIDE the create
    transaction, after the post row (and its history) exists. ``extra`` is
    the create request's opaque object (``{}`` when not sent); posts never
    stores it. A replayed ``client_key`` returns the first post and does not
    run the hook again.
``extra_reader``
    ``reader(*, posts, request) -> {post_id: dict}`` — once per kind per
    presented page; the dict becomes the response's read-only ``extra``.
    A failing reader degrades to ``extra: null`` (logged), like author cards.
    Every viewer of a post receives its ``extra``: the reader filters by
    ``request`` itself.

A hook refuses with :class:`HookRefused`, naming an error key the host
registered (``register_service_errors``); the endpoint answers with that key
and a 4xx status. Any other exception is a failure. Either way the create
transaction rolls back whole: no post without the host's half of the fact.
Side effects outside the database are the hook's own to undo.
"""
from __future__ import annotations

import json
import logging

from .services import PostsError

logger = logging.getLogger(__name__)


class HookRefused(PostsError):
    """A host hook said no, in its own words.

    ``error_key`` (also ``key``) is the host's registered error key,
    ``status`` the HTTP status to answer with (4xx; anything else answers
    400), ``params`` its template parameters. A :class:`PostsError`, so a
    host door that calls ``create_post`` renders it like any other refusal.
    """

    def __init__(self, error_key: str, *, status: int = 400, params: dict | None = None):
        try:
            status = int(status)
        except (TypeError, ValueError):
            status = 400
        super().__init__(status if 400 <= status < 500 else 400, error_key, params)
        self.error_key = error_key


class ExtraTooLarge(ValueError):
    """``extra`` serializes to more than ``EXTRA_MAX_BYTES``."""


def resolve(value):
    """A kind's hook value -> callable or ``None``; raises ImportError /
    TypeError for a value that is neither (system check E007 names it)."""
    if not value:
        return None
    if isinstance(value, str):
        from django.utils.module_loading import import_string

        value = import_string(value)
    if not callable(value):
        raise TypeError(f"{value!r} is not callable")
    return value


def extra_size(extra: dict) -> int:
    return len(json.dumps(extra, separators=(",", ":"), ensure_ascii=False, default=str).encode())


def check_extra(extra) -> dict:
    """An opaque ``extra``: a JSON object within ``EXTRA_MAX_BYTES``."""
    from .conf import posts_settings

    if extra is None:
        return {}
    if not isinstance(extra, dict):
        raise TypeError("extra must be a JSON object")
    if extra_size(extra) > int(posts_settings.EXTRA_MAX_BYTES):
        raise ExtraTooLarge(extra_size(extra))
    return extra


def run_create_hook(*, post, kind, extra: dict, request) -> None:
    hook = resolve(kind.create_hook)
    if hook is not None:
        hook(post=post, kind=kind, extra=extra, request=request)


def read_extra(posts, request, kinds: dict) -> dict:
    """``{post_id: dict}`` from each kind's ``extra_reader``, one call per kind."""
    by_kind: dict = {}
    for post in posts:
        kind = kinds.get(post.kind)
        if kind is not None and kind.extra_reader:
            by_kind.setdefault(post.kind, []).append(post)
    out: dict = {}
    for name, rows in by_kind.items():
        try:
            reader = resolve(kinds[name].extra_reader)
            answer = reader(posts=rows, request=request) or {}
        except Exception:  # noqa: BLE001 — a read degrades, it never fails the page
            logger.warning("posts: extra_reader of kind %r failed", name, exc_info=True)
            continue
        for post in rows:
            value = answer.get(post.pk, answer.get(str(post.pk)))
            if isinstance(value, dict):
                out[post.pk] = value
    return out


__all__ = ["ExtraTooLarge", "HookRefused", "check_extra", "read_extra", "resolve", "run_create_hook"]
