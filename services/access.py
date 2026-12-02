"""Who may read and do what — one place, used by every read and write.

Hidden is absent: a post the caller may not see answers the same 404 as one
that does not exist. Capabilities are asked of the scope provider once per
(request, scope, capability) and remembered on the request.
"""
from __future__ import annotations

from types import SimpleNamespace

from ..errors import ERR_403_FORBIDDEN, ERR_403_WRITE_REQUIRES_ACCOUNT, ERR_404_POST_NOT_FOUND
from ..kinds import ACTOR_AUTHOR, Kind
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


def may_act(request) -> bool:
    """Whether the caller passes the write wall at all (what
    :func:`require_writer` enforces): every offered action is ANDed with it."""
    from ..conf import posts_settings

    if viewer_id(request) is None:
        return False
    return not posts_settings.WRITE_REQUIRES_ACCOUNT or _has_account(getattr(request, "user", None))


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
    """Holds any capability that moves posts of this kind's lifecycle."""
    lc = kind.lifecycle
    return bool(lc) and any(holds(request, scope_key, cap) for cap in sorted(lc.capabilities()))


def may_follow(request, post, kind: Kind, rule) -> bool:
    """Whether the caller may take ``rule`` on ``post``."""
    if rule.actor == ACTOR_AUTHOR:
        viewer = viewer_id(request)
        return viewer is not None and viewer == str(post.author_id)
    return holds(request, post.scope_key, rule.capability)


def may_assign(request, scope_key: str, kind: Kind) -> bool:
    return bool(kind.lifecycle) and holds(request, scope_key, kind.lifecycle.assign_capability)


def is_publisher(request, scope_key: str, kind: Kind) -> bool:
    """Publishes, approves, returns and unpublishes anyone's post of the kind.

    A kind without a publish capability lets its writers publish their own
    posts; anyone else's then needs the moderate capability.
    """
    if kind.publish_capability and holds(request, scope_key, kind.publish_capability):
        return True
    return may_moderate(request, scope_key, kind)


def may_publish_own(request, scope_key: str, kind: Kind) -> bool:
    """May the author publish their own post directly (no premoderation)?"""
    if kind.publish_capability:
        return holds(request, scope_key, kind.publish_capability)
    return may_write(request, scope_key, kind)


def sees_all_of_kind(request, scope_key: str, kind: Kind) -> bool:
    """Whether the caller reads every post of ``kind`` in the scope, not
    only their own (``read: author`` kinds): the processing side — who
    moves, assigns or may be assigned — publishers and moderators."""
    if kind.read != "author":
        return True
    lc = kind.lifecycle
    return (may_transition(request, scope_key, kind) or may_assign(request, scope_key, kind)
            or bool(lc and holds(request, scope_key, lc.assignee_capability))
            or may_moderate(request, scope_key, kind) or is_publisher(request, scope_key, kind))


def bypasses_audience(request, scope_key: str, kind: Kind) -> bool:
    """Publishers and moderators see every addressed post of the kind."""
    return is_publisher(request, scope_key, kind) or may_moderate(request, scope_key, kind)


#: Statuses only the author and the kind's publishers see.
STAGED_STATUSES = (ContentStatus.DRAFT, ContentStatus.PENDING_MODERATION, ContentStatus.UNPUBLISHED)


def can_see(request, post, kind: Kind) -> bool:
    viewer = viewer_id(request)
    is_author = viewer is not None and viewer == str(post.author_id)
    if post.status == ContentStatus.DELETED:
        return False
    if not can_read_scope(request, post.scope_key):
        return False
    if post.status == ContentStatus.BLOCKED and not (is_author or may_moderate(request, post.scope_key, kind)):
        return False
    if post.status in STAGED_STATUSES and not (is_author or is_publisher(request, post.scope_key, kind)):
        return False
    if not is_author and not sees_all_of_kind(request, post.scope_key, kind):
        return False
    if (post.status == ContentStatus.PUBLISHED and post.audience and not is_author
            and not bypasses_audience(request, post.scope_key, kind)):
        from .audience import member_keys

        if not set(post.audience) & set(member_keys(request, post.scope_key)):
            return False
    return True


def forbidden() -> PostsError:
    return PostsError(403, ERR_403_FORBIDDEN)


def not_found() -> PostsError:
    return PostsError(404, ERR_404_POST_NOT_FOUND)


__all__ = [
    "STAGED_STATUSES", "bypasses_audience", "can_read_scope", "can_see", "forbidden", "holds",
    "is_publisher", "may_act", "may_assign", "may_follow", "may_moderate", "may_publish_own",
    "may_transition", "may_write", "not_found", "require_writer", "sees_all_of_kind", "viewer_id",
]
