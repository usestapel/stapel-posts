"""The scope seam: which scope a request writes into, who reads it, who may do what.

The module is scope-agnostic: ``Post.scope_key`` is an opaque string the
host owns. A ``ScopeProvider`` (dotted path in
``STAPEL_POSTS["SCOPE_PROVIDER"]``) answers three questions. Each answers
False for "no" and raises ``MandateUnavailable`` (503) for "could not find
out" — admitting on a failed lookup is how such a seam ends up open.
"""
from __future__ import annotations

from stapel_core.django.scope import MandateScopeMixin


class ScopeProvider:
    """Contract. Subclass and point ``STAPEL_POSTS["SCOPE_PROVIDER"]`` at it."""

    def resolve(self, request) -> str:
        """The scope_key a request reads from and writes into."""
        raise NotImplementedError

    def can_read(self, request, scope_key: str) -> bool:
        """May the caller read posts of ``scope_key`` at all?"""
        raise NotImplementedError

    def has_capability(self, request, scope_key: str, capability: str) -> bool:
        """Does the caller hold ``capability`` in ``scope_key``? Asked for a
        kind's write, moderate and transition capabilities."""
        raise NotImplementedError

    def member_holds(self, scope_key: str, user_id: str, capability: str) -> bool:
        """Does user ``user_id`` (not the caller) hold ``capability`` in
        ``scope_key``? Asked when a post is assigned to someone. Optional:
        a provider that does not answer makes assignment answer 503
        ``posts_assignee_unverifiable`` (and system check W003 says so)."""
        raise NotImplementedError


class DefaultScopeProvider(MandateScopeMixin, ScopeProvider):
    """Single global scope (``""``). Every authenticated caller reads; a
    capability is held by whoever holds a mandate somewhere (staff of some
    workspace) — in a standalone deployment, by everyone signed in.

    Swap for a workspace-aware provider in a multi-tenant deployment: this
    one does not separate one tenant's posts from another's.
    """

    def resolve(self, request) -> str:
        return ""

    def can_read(self, request, scope_key: str) -> bool:
        user = getattr(request, "user", None)
        return bool(user is not None and getattr(user, "is_authenticated", False))

    def has_capability(self, request, scope_key: str, capability: str) -> bool:
        return self.mandate_admits(request)

    def member_holds(self, scope_key: str, user_id: str, capability: str) -> bool:
        """An existing, active account — mandated unless standalone."""
        from types import SimpleNamespace

        from django.contrib.auth import get_user_model

        from django.core.exceptions import ValidationError

        try:
            user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        except (TypeError, ValueError, ValidationError):
            user = None
        if user is None:
            return False
        return self.mandate_admits(SimpleNamespace(user=user))


def get_scope_provider() -> ScopeProvider:
    from .conf import posts_settings

    provider = posts_settings.SCOPE_PROVIDER
    return provider() if isinstance(provider, type) else provider


__all__ = ["DefaultScopeProvider", "ScopeProvider", "get_scope_provider"]
