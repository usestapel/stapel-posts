"""Who may read and do what — one place, used by every read and write.

Hidden is absent: a post the caller may not see answers the same 404 as one
that does not exist. Capabilities are asked of the scope provider once per
(request, scope, capability) and remembered on the request.
"""
from __future__ import annotations

from types import SimpleNamespace

from ..errors import ERR_403_FORBIDDEN, ERR_403_WRITE_REQUIRES_ACCOUNT, ERR_404_POST_NOT_FOUND
from ..kinds import Kind
from ..models import ContentStatus
from ..scope import get_scope_provider
from . import PostsError

_CACHE_ATTR = "_stapel_posts_capabilities"


def viewer_id(request) -> str | None:
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return str(user.pk)


def _has_account(user) -> bool:
    from stapel_core.django.api.permissions import IsNotAnonymousUser

    return IsNotAnonymousUser().has_permission(SimpleNamespace(user=user), None)


def require_writer(request) -> str:
    """The guest wall, then the caller's id."""
    from ..conf import posts_settings

    user = getattr(request, "user", None)
    if viewer_id(request) is None:
        raise PostsError(403, ERR_403_WRITE_REQUIRES_ACCOUNT)
    if posts_settings.WRITE_REQUIRES_ACCOUNT and not _has_account(user):
        raise PostsError(403, ERR_403_WRITE_REQUIRES_ACCOUNT)
    return str(user.pk)


def _ask(request, scope_key: str, question: str, capability: str = "") -> bool:
    cache = getattr(request, _CACHE_ATTR, None)
    if cache is None:
        cache = {}
        try:
            setattr(request, _CACHE_ATTR, cache)
        except AttributeError:
            pass
    key = (question, scope_key, capability)
    if key not in cache:
        provider = get_scope_provider()
        if question == "read":
            cache[key] = bool(provider.can_read(request, scope_key))
        else:
            cache[key] = bool(provider.has_capability(request, scope_key, capability))
    return cache[key]


def can_read_scope(request, scope_key: str) -> bool:
    return _ask(request, scope_key, "read")


def holds(request, scope_key: str, capability: str) -> bool:
    """``capability`` in ``scope_key``; an empty capability is held by nobody."""
    if not capability:
        return False
    return _ask(request, scope_key, "cap", capability)


def may_write(request, scope_key: str, kind: Kind) -> bool:
    """A kind with no write capability is written by any scope reader."""
    if kind.write_capability:
        return holds(request, scope_key, kind.write_capability)
    return can_read_scope(request, scope_key)


def may_moderate(request, scope_key: str, kind: Kind) -> bool:
    return holds(request, scope_key, kind.moderate_capability)


def may_transition(request, scope_key: str, kind: Kind) -> bool:
    return bool(kind.lifecycle) and holds(request, scope_key, kind.lifecycle.transition_capability)


def sees_all_of_kind(request, scope_key: str, kind: Kind) -> bool:
    """Whether the caller reads every post of ``kind`` in the scope, not
    only their own (``read: author`` kinds)."""
    if kind.read != "author":
        return True
    return may_transition(request, scope_key, kind) or may_moderate(request, scope_key, kind)


def can_see(request, post, kind: Kind) -> bool:
    viewer = viewer_id(request)
    is_author = viewer is not None and viewer == str(post.author_id)
    if post.status == ContentStatus.DELETED:
        return False
    if not can_read_scope(request, post.scope_key):
        return False
    if post.status == ContentStatus.BLOCKED and not (is_author or may_moderate(request, post.scope_key, kind)):
        return False
    if not is_author and not sees_all_of_kind(request, post.scope_key, kind):
        return False
    return True


def forbidden() -> PostsError:
    return PostsError(403, ERR_403_FORBIDDEN)


def not_found() -> PostsError:
    return PostsError(404, ERR_404_POST_NOT_FOUND)


__all__ = [
    "can_read_scope", "can_see", "forbidden", "holds", "may_moderate", "may_transition",
    "may_write", "not_found", "require_writer", "sees_all_of_kind", "viewer_id",
]
