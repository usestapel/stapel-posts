"""Who may read and do what — one place, used by every read and write.

Hidden is absent: a post the caller may not see answers the same 404 as one
that does not exist. Capabilities are asked of the scope provider once per
(request, scope, capability) and remembered on the request.
"""
from __future__ import annotations

from types import SimpleNamespace

from ..errors import ERR_403_FORBIDDEN, ERR_403_WRITE_REQUIRES_ACCOUNT, ERR_404_POST_NOT_FOUND
from ..kinds import ACTOR_AUTHOR, ACTOR_CAPABILITY_PREFIX, REACHES, Kind
from ..models import ContentStatus
from ..scope import get_scope_provider
from . import PostsError

_CACHE_ATTR = "_stapel_posts_capabilities"
READ_AUTHOR, READ_POST = "author", "post"
REACH_SCOPE, REACH_AUTHOR = REACHES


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


def is_processing_side(request, scope_key: str, kind: Kind) -> bool:
    """Who handles posts of ``kind`` in the scope: moves, assigns, may be
    assigned, moderates or publishes. Reads every post of the kind whatever
    its reach."""
    lc = kind.lifecycle
    return (may_transition(request, scope_key, kind) or may_assign(request, scope_key, kind)
            or bool(lc and holds(request, scope_key, lc.assignee_capability))
            or may_moderate(request, scope_key, kind) or is_publisher(request, scope_key, kind))


def sees_all_of_kind(request, scope_key: str, kind: Kind) -> bool:
    """Whether the caller reads every post of ``kind`` in the scope, not
    only their own and the ones the read rule opens to them: everybody for a
    ``read: scope`` kind, the processing side for ``author`` and ``post``."""
    if kind.read not in (READ_AUTHOR, READ_POST):
        return True
    return is_processing_side(request, scope_key, kind)


def effective_reach(post, kind: Kind) -> str:
    """``scope`` or ``author`` for this post: the kind's policy, or for a
    ``read: "post"`` kind the post's own; an unstamped or unknown value is
    ``author``."""
    if kind.read == READ_POST:
        return post.reach if post.reach in REACHES else REACH_AUTHOR
    return REACH_AUTHOR if kind.read == READ_AUTHOR else REACH_SCOPE


def may_change_reach(request, post, kind: Kind, to: str | None = None) -> bool:
    """Exactly what :func:`~stapel_posts.services.posts.set_reach` admits from
    the caller on ``post`` now, to ``to`` (default: the other value than the
    effective one; ``PostResponse.reach_editable``). The caller must stay a
    reader after the change: narrowing to ``author`` is for the author and
    the processing side only, so a change never locks out the one who made
    it (E001 holds a ``reach_change`` capability to the processing side)."""
    if kind.read != READ_POST or post.status == ContentStatus.DELETED or not may_act(request):
        return False
    if to is None:
        to = REACH_SCOPE if effective_reach(post, kind) == REACH_AUTHOR else REACH_AUTHOR
    viewer = viewer_id(request)
    is_author = viewer == str(post.author_id)
    admitted = False
    for actor in kind.reach_change:
        if actor == ACTOR_AUTHOR:
            admitted = is_author
        else:
            admitted = holds(request, post.scope_key, actor[len(ACTOR_CAPABILITY_PREFIX):])
        if admitted:
            break
    if not admitted:
        return False
    return to != REACH_AUTHOR or is_author or is_processing_side(request, post.scope_key, kind)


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
    if (not is_author and effective_reach(post, kind) == REACH_AUTHOR
            and not is_processing_side(request, post.scope_key, kind)):
        return False
    if (post.status == ContentStatus.PUBLISHED and post.audience and not is_author
            and not bypasses_audience(request, post.scope_key, kind)):
        from .audience import member_keys

        if not set(post.audience) & set(member_keys(request, post.scope_key)):
            return False
    return True


def active_users(user_ids) -> dict:
    """``{str(pk): user}`` of the active accounts among ``user_ids``."""
    from django.contrib.auth import get_user_model
    from django.core.exceptions import ValidationError

    model = get_user_model()
    pks = []
    for raw in user_ids:
        try:
            pks.append(model._meta.pk.to_python(str(raw)))
        except (TypeError, ValueError, ValidationError):
            continue
    if not pks:
        return {}
    return {str(u.pk): u for u in model.objects.filter(pk__in=pks, is_active=True)}


def request_for(user):
    """A bare request carrying only ``user``: how the read rules are asked
    about someone who is not the caller. The scope provider sees no headers
    and must answer from ``user`` and the ``scope_key`` it is given."""
    from django.http import HttpRequest

    request = HttpRequest()
    request.user = user
    return request


def readers_among(post, user_ids) -> list[str]:
    """The ids in ``user_ids`` who may read ``post`` NOW, in the given order.

    The same rule as a read of ``posts/<id>/``: scope membership
    (``ScopeProvider.can_read``), the post's reach and capabilities,
    the publication status and the audience. Unknown, inactive or malformed
    ids are dropped; a deleted post or an unregistered kind has no readers.
    For event subscribers that turn a posts fact into a notice later than
    the fact: filter the recipients at send time. "Could not find out"
    (``MandateUnavailable``, an unreachable audience resolver) raises, so the
    event can be retried instead of reaching or skipping people on a guess.
    """
    from ..kinds import UnknownKind, get_kind

    wanted = list(dict.fromkeys(str(u) for u in user_ids or [] if u not in (None, "")))
    if not wanted or post.status == ContentStatus.DELETED:
        return []
    try:
        kind = get_kind(post.kind)
    except UnknownKind:
        return []
    users = active_users(wanted)
    return [uid for uid in wanted if uid in users and can_see(request_for(users[uid]), post, kind)]


def forbidden() -> PostsError:
    return PostsError(403, ERR_403_FORBIDDEN)


def not_found() -> PostsError:
    return PostsError(404, ERR_404_POST_NOT_FOUND)


__all__ = [
    "REACH_AUTHOR", "REACH_SCOPE", "STAGED_STATUSES", "active_users", "bypasses_audience", "can_read_scope",
    "can_see", "effective_reach", "forbidden", "holds", "is_processing_side", "is_publisher", "may_act",
    "may_assign", "may_change_reach", "may_follow", "may_moderate", "may_publish_own",
    "may_transition", "may_write", "not_found", "readers_among", "request_for", "require_writer",
    "sees_all_of_kind", "viewer_id",
]
