"""Kinds and lifecycles — what a post is, as data.

A KIND says who writes it, whether it needs a title, who reads it, whether
it has a lifecycle and whether it may open a discussion. ``KINDS`` merges
over :data:`~stapel_posts.conf.BUILTIN_KINDS` (``None`` removes a kind) and
every policy is completed key by key from the built-in ``post`` policy, so
a host states only what differs.

A LIFECYCLE is a small state machine: ``initial``, ``states`` (each may be
``terminal``), ``transitions`` ``{from: [to, ...]}``, the
``transition_capability`` that may move a post, and an optional
``due_hours`` that stamps ``due_at`` on creation. Changing a lifecycle is a
settings edit; rows already in a state that no longer exists need a data
migration of their own (``checks.py`` cannot see rows).
"""
from __future__ import annotations

from dataclasses import dataclass, field

TITLE_POLICIES = ("required", "optional", "none")
READ_POLICIES = ("scope", "author")
EDIT_POLICIES = ("always", "initial", "never")


class UnknownKind(LookupError):
    """The kind is not registered here."""


@dataclass(frozen=True)
class Lifecycle:
    name: str
    initial: str
    states: dict
    transitions: dict
    transition_capability: str
    due_hours: float | None = None

    def is_terminal(self, state: str) -> bool:
        return bool((self.states.get(state) or {}).get("terminal"))

    def allowed(self, from_state: str) -> list[str]:
        return list(self.transitions.get(from_state) or [])

    def label(self, state: str) -> str:
        return str((self.states.get(state) or {}).get("label") or "")


@dataclass(frozen=True)
class Kind:
    name: str
    write_capability: str = ""
    moderate_capability: str = ""
    title: str = "optional"
    lifecycle: Lifecycle | None = None
    read: str = "scope"
    author_edits: str = "always"
    discussion: bool = True
    notify_state_change: str = ""
    raw: dict = field(default_factory=dict, compare=False)


def kind_policies() -> dict:
    """``{name: policy dict}`` — built-ins merged with ``KINDS``, completed."""
    from .conf import BUILTIN_KINDS, posts_settings

    base = dict(BUILTIN_KINDS["post"])
    merged = {name: dict(policy) for name, policy in BUILTIN_KINDS.items()}
    for name, policy in dict(posts_settings.KINDS or {}).items():
        if policy is None:
            merged.pop(name, None)
        else:
            merged[name] = dict(policy)
    return {name: {**base, **policy} for name, policy in merged.items()}


def lifecycle(name: str) -> Lifecycle | None:
    from .conf import posts_settings

    if not name:
        return None
    raw = dict(posts_settings.LIFECYCLES or {}).get(name)
    if not raw:
        return None
    due = raw.get("due_hours")
    return Lifecycle(
        name=name,
        initial=str(raw.get("initial") or ""),
        states=dict(raw.get("states") or {}),
        transitions={k: list(v or []) for k, v in dict(raw.get("transitions") or {}).items()},
        transition_capability=str(raw.get("transition_capability") or ""),
        due_hours=float(due) if due not in (None, "") else None,
    )


def get_kind(name: str) -> Kind:
    policy = kind_policies().get(str(name or ""))
    if policy is None:
        raise UnknownKind(name)
    return Kind(
        name=str(name),
        write_capability=str(policy.get("write_capability") or ""),
        moderate_capability=str(policy.get("moderate_capability") or ""),
        title=str(policy.get("title") or "optional"),
        lifecycle=lifecycle(str(policy.get("lifecycle") or "")),
        read=str(policy.get("read") or "scope"),
        author_edits=str(policy.get("author_edits") or "always"),
        discussion=bool(policy.get("discussion", True)),
        notify_state_change=str(policy.get("notify_state_change") or ""),
        raw=policy,
    )


def kind_names() -> list[str]:
    return sorted(kind_policies())


__all__ = [
    "EDIT_POLICIES", "READ_POLICIES", "TITLE_POLICIES", "Kind", "Lifecycle", "UnknownKind",
    "get_kind", "kind_names", "kind_policies", "lifecycle",
]
