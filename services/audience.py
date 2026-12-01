"""Audience: opaque host keys a post is addressed to, asked by name.

Posts never interprets a key. Two host Functions answer:

- ``AUDIENCE_RESOLVER`` ``{scope_key, user_id}`` -> ``{keys}`` — the keys the
  user belongs to in the scope. Called ONCE per (request, scope) and
  remembered; lists filter in SQL against the ``PostAudience`` index
  (``no keys`` OR ``a key the user belongs to``), so a page costs one call
  however many rows it has.
- ``AUDIENCE_RECIPIENTS`` ``{scope_key, keys, count_only}`` ->
  ``{count, unknown_keys, user_ids?}`` — validates keys on write, counts
  recipients for a preview, lists them for the important-post notification.
  Empty ``keys`` means the whole scope.

A failing Function is "could not find out": 503, never an empty answer.
"""
from __future__ import annotations

import logging

from django.db.models import Exists, OuterRef, Q

from ..errors import (
    ERR_400_AUDIENCE_INVALID,
    ERR_400_AUDIENCE_NOT_ALLOWED,
    ERR_503_AUDIENCE_UNAVAILABLE,
)
from ..models import AUDIENCE_KEY_MAX_LENGTH, PostAudience
from . import PostsError

logger = logging.getLogger(__name__)

MAX_AUDIENCE_KEYS = 50
_CACHE_ATTR = "_stapel_posts_audience_keys"


def _call(name: str, payload: dict) -> dict:
    from stapel_core.comm import call, function_unreachable_reason

    if function_unreachable_reason(name):
        raise PostsError(503, ERR_503_AUDIENCE_UNAVAILABLE)
    try:
        reply = call(name, payload)
    except Exception as exc:  # noqa: BLE001 — any provider failure is "unknown"
        logger.warning("posts: %s failed", name, exc_info=True)
        raise PostsError(503, ERR_503_AUDIENCE_UNAVAILABLE) from exc
    if not isinstance(reply, dict):
        raise PostsError(503, ERR_503_AUDIENCE_UNAVAILABLE)
    return reply


def member_keys(request, scope_key: str) -> list[str]:
    """The audience keys the caller belongs to in ``scope_key`` (cached)."""
    from ..conf import posts_settings
    from .access import viewer_id

    cache = getattr(request, _CACHE_ATTR, None)
    if cache is None:
        cache = {}
        try:
            setattr(request, _CACHE_ATTR, cache)
        except AttributeError:
            pass
    if scope_key in cache:
        return cache[scope_key]
    name = str(posts_settings.AUDIENCE_RESOLVER or "")
    user_id = viewer_id(request)
    if not name or user_id is None:
        keys: list[str] = []
    else:
        reply = _call(name, {"scope_key": scope_key, "user_id": user_id})
        raw = reply.get("keys")
        if not isinstance(raw, list):
            raise PostsError(503, ERR_503_AUDIENCE_UNAVAILABLE)
        keys = sorted({str(k) for k in raw})
    cache[scope_key] = keys
    return keys


def visible_q(keys: list[str]) -> Q:
    """Rows addressed to the whole scope or to one of ``keys``."""
    addressed = Exists(PostAudience.objects.filter(post=OuterRef("pk")))
    if not keys:
        return ~addressed
    hit = Exists(PostAudience.objects.filter(post=OuterRef("pk"), key__in=keys))
    return ~addressed | hit


def clean_keys(raw) -> list[str]:
    keys = list(dict.fromkeys(str(k).strip() for k in (raw or []) if str(k).strip()))
    if len(keys) > MAX_AUDIENCE_KEYS or any(len(k) > AUDIENCE_KEY_MAX_LENGTH for k in keys):
        raise PostsError(400, ERR_400_AUDIENCE_INVALID, {"keys": ",".join(k[:64] for k in keys[:5])})
    return keys


def recipients(scope_key: str, keys: list[str], *, count_only: bool) -> dict:
    """``{count, unknown_keys, user_ids}`` from ``AUDIENCE_RECIPIENTS``."""
    from ..conf import posts_settings

    name = str(posts_settings.AUDIENCE_RECIPIENTS or "")
    if not name:
        raise PostsError(503, ERR_503_AUDIENCE_UNAVAILABLE)
    reply = _call(name, {"scope_key": scope_key, "keys": list(keys), "count_only": bool(count_only)})
    unknown = [str(k) for k in (reply.get("unknown_keys") or [])]
    user_ids = sorted({str(u) for u in (reply.get("user_ids") or []) if u})
    count = reply.get("count")
    if not isinstance(count, int) or isinstance(count, bool):
        if count_only:
            raise PostsError(503, ERR_503_AUDIENCE_UNAVAILABLE)
        count = len(user_ids)
    return {"count": count, "unknown_keys": unknown, "user_ids": user_ids}


def validate(kind, scope_key: str, raw) -> list[str]:
    """Cleaned keys a post of ``kind`` may carry in ``scope_key``."""
    keys = clean_keys(raw)
    if not keys:
        return []
    if not kind.audience:
        raise PostsError(400, ERR_400_AUDIENCE_NOT_ALLOWED)
    answer = recipients(scope_key, keys, count_only=True)
    if answer["unknown_keys"]:
        raise PostsError(400, ERR_400_AUDIENCE_INVALID, {"keys": ",".join(answer["unknown_keys"][:5])})
    return keys


def write_index(post, keys: list[str]) -> None:
    """Rewrite the ``PostAudience`` rows of ``post`` (inside its transaction)."""
    PostAudience.objects.filter(post=post).exclude(key__in=keys).delete()
    have = set(PostAudience.objects.filter(post=post).values_list("key", flat=True))
    PostAudience.objects.bulk_create([PostAudience(post=post, key=k) for k in keys if k not in have])


__all__ = ["MAX_AUDIENCE_KEYS", "clean_keys", "member_keys", "recipients", "validate", "visible_q",
           "write_index"]
