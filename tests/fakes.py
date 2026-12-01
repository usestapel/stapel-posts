"""Fake neighbours: a scope provider, profiles' cards and chat's room Function."""
from __future__ import annotations

from stapel_posts.scope import ScopeProvider

SCOPE = "ws-1"


class Space:
    """Who is in the one test workspace and what they may do."""

    members: set = set()
    capabilities: set = set()

    @classmethod
    def reset(cls):
        cls.members = set()
        cls.capabilities = set()

    @classmethod
    def add(cls, user, *caps):
        cls.members.add(str(user.pk))
        for cap in caps:
            cls.capabilities.add((str(user.pk), cap))


class SpaceScope(ScopeProvider):
    def resolve(self, request):
        return SCOPE

    def can_read(self, request, scope_key):
        user = getattr(request, "user", None)
        return scope_key == SCOPE and user is not None and str(user.pk) in Space.members

    def has_capability(self, request, scope_key, capability):
        return self.can_read(request, scope_key) and (str(request.user.pk), capability) in Space.capabilities


class _FakeFunction:
    name = ""

    def __init__(self):
        self.calls: list[dict] = []
        self.fail = False

    def install(self):
        from stapel_core.comm.registry import function_registry

        function_registry.register(self.name, self)

    def uninstall(self):
        from stapel_core.comm.registry import function_registry

        with function_registry._lock:
            function_registry._providers.pop(self.name, None)
            function_registry._schemas.pop(self.name, None)


class FakeCards(_FakeFunction):
    """``profiles.public_cards``: a card for every id it knows."""

    name = "profiles.public_cards"

    def __init__(self):
        super().__init__()
        self.names: dict[str, str] = {}
        self.avatars: dict[str, dict] = {}

    def __call__(self, payload):
        self.calls.append(dict(payload))
        if self.fail:
            raise RuntimeError("profiles is down")
        ids = [str(u) for u in payload["user_ids"]]
        return {
            "profiles": {
                u: {"user_id": u, "display_name": self.names[u], "avatar": self.avatars.get(u),
                    "member_since": None, "seller_type": None}
                for u in ids if u in self.names
            },
            "missing": [u for u in ids if u not in self.names],
        }


class FakeChat(_FakeFunction):
    """``chat.open_subject_room``: one room id per (scope, subject)."""

    name = "chat.open_subject_room"

    def __init__(self):
        super().__init__()
        self.rooms: dict[tuple, str] = {}

    def __call__(self, payload):
        self.calls.append(dict(payload))
        if self.fail:
            raise RuntimeError("chat is down")
        key = (payload["scope_key"], payload["subject_type"], payload["subject_key"])
        created = key not in self.rooms
        if created:
            self.rooms[key] = f"room-{len(self.rooms) + 1}"
        return {"conversation_id": self.rooms[key], "created": created}


class FakeAudienceResolver(_FakeFunction):
    """``AUDIENCE_RESOLVER``: the keys each user belongs to."""

    name = "test.audience_keys"

    def __init__(self):
        super().__init__()
        self.membership: dict[str, list[str]] = {}

    def __call__(self, payload):
        self.calls.append(dict(payload))
        if self.fail:
            raise RuntimeError("directory is down")
        return {"keys": list(self.membership.get(str(payload["user_id"]), []))}


class FakeAudienceRecipients(_FakeFunction):
    """``AUDIENCE_RECIPIENTS``: who is behind each key; [] = everyone."""

    name = "test.audience_recipients"

    def __init__(self, resolver: FakeAudienceResolver):
        super().__init__()
        self.resolver = resolver
        self.keys: set[str] = set()
        self.everyone: set[str] = set()

    def __call__(self, payload):
        self.calls.append(dict(payload))
        if self.fail:
            raise RuntimeError("directory is down")
        keys = list(payload["keys"])
        unknown = [k for k in keys if k not in self.keys]
        if keys:
            ids = {u for u, ks in self.resolver.membership.items() if set(ks) & set(keys)}
        else:
            ids = set(self.everyone)
        out = {"count": len(ids), "unknown_keys": unknown}
        if not payload.get("count_only"):
            out["user_ids"] = sorted(ids)
        return out
