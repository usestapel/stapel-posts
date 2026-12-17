"""Kinds and lifecycles — what a post is, as data.

A KIND says who writes it, whether it needs a title, who reads it (the
whole scope, the author and the processing side, or per post: ``read:
"post"`` with ``reach_default`` / ``reach_change``), how it
is published (drafts, premoderation), its category vocabulary, whether it
may be addressed to an audience, whether it has a lifecycle and whether it
may open a discussion. ``KINDS`` merges over
:data:`~stapel_posts.conf.BUILTIN_KINDS` (``None`` removes a kind) and every
policy is completed key by key from the built-in ``post`` policy, so a host
states only what differs.

A LIFECYCLE is a small state machine: ``initial``, ``states`` (each may be
``terminal``; ``finished`` — the work is over but the state may be left
again; or ``stops_due`` — waiting on someone outside the processing side,
never overdue), ``transitions`` ``{from: [rule, ...]}``, an optional
``due_hours`` that stamps ``due_at`` on creation, who may assign and
``assign_moves`` ``{from: to}`` (assigning someone in ``from`` moves the
post to ``to`` in the same transaction). A rule
is a bare target state (moved by ``transition_capability``), a pair
``[to, actor]`` or ``{"to", "actor", "note"}`` where ``actor`` is
``capability:<name>`` or ``author`` and ``note`` is ``"required"`` or
``"optional"``. Changing a lifecycle is a settings edit; rows already in a
state that no longer exists need a data migration of their own
(``checks.py`` cannot see rows).
"""
from __future__ import annotations

from dataclasses import dataclass, field

TITLE_POLICIES = ("required", "optional", "none")
READ_POLICIES = ("scope", "author", "post")
#: Who reads one post of a ``read: "post"`` kind: the whole scope, or its
#: author and the processing side.
REACHES = ("scope", "author")
#: ``reach_change``: nobody changes a post's reach after creation.
REACH_CHANGE_NEVER = "never"
EDIT_POLICIES = ("always", "initial", "never")
ACTOR_AUTHOR = "author"
ACTOR_CAPABILITY_PREFIX = "capability:"
NOTE_POLICIES = ("optional", "required")
#: ``author_unpublish`` / ``author_delete``.
AUTHOR_MOVE_POLICIES = ("always", "initial", "never")
#: ``extra`` on create.
EXTRA_POLICIES = ("none", "optional", "required")


class UnknownKind(LookupError):
    """The kind is not registered here."""


class InvalidRule(ValueError):
    """A transition rule that cannot be read."""


@dataclass(frozen=True)
class Rule:
    """One allowed move: to ``to``, by ``actor``, with a note policy."""

    to: str
    actor: str
    note: str = "optional"

    @property
    def capability(self) -> str:
        if self.actor.startswith(ACTOR_CAPABILITY_PREFIX):
            return self.actor[len(ACTOR_CAPABILITY_PREFIX):]
        return ""


def parse_rule(raw, default_capability: str) -> Rule:
    """A rule from its settings form; raises :class:`InvalidRule`."""
    if isinstance(raw, str):
        if not default_capability:
            raise InvalidRule(f"bare target {raw!r} needs a transition_capability")
        return Rule(to=raw, actor=ACTOR_CAPABILITY_PREFIX + default_capability)
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        to, actor = raw
        note = "optional"
    elif isinstance(raw, dict):
        to, actor, note = raw.get("to"), raw.get("actor"), raw.get("note", "optional")
        if actor in (None, ""):
            if not default_capability:
                raise InvalidRule(f"rule to {to!r} has no actor and no transition_capability")
            actor = ACTOR_CAPABILITY_PREFIX + default_capability
    else:
        raise InvalidRule(f"unreadable rule {raw!r}")
    if not isinstance(to, str) or not to:
        raise InvalidRule(f"rule {raw!r} has no target state")
    actor = str(actor or "")
    if actor != ACTOR_AUTHOR and not (
        actor.startswith(ACTOR_CAPABILITY_PREFIX) and len(actor) > len(ACTOR_CAPABILITY_PREFIX)
    ):
        raise InvalidRule(f"actor {actor!r} is neither 'author' nor 'capability:<name>'")
    if note not in NOTE_POLICIES:
        raise InvalidRule(f"note must be one of {NOTE_POLICIES}")
    return Rule(to=to, actor=actor, note=note)


@dataclass(frozen=True)
class Lifecycle:
    name: str
    initial: str
    states: dict
    transitions: dict
    transition_capability: str
    due_hours: float | None = None
    assign_capability: str = ""
    assignee_capability: str = ""
    assign_moves: dict = field(default_factory=dict)

    def is_terminal(self, state: str) -> bool:
        return bool((self.states.get(state) or {}).get("terminal"))

    def is_finished(self, state: str) -> bool:
        """The work is over: a ``finished`` state (it may still be left, a
        reopen) or a terminal one (it may not)."""
        return self.is_terminal(state) or bool((self.states.get(state) or {}).get("finished"))

    def stops_due(self, state: str) -> bool:
        """Finished, or waiting on someone the due time does not measure."""
        return self.is_finished(state) or bool((self.states.get(state) or {}).get("stops_due"))

    def assign_move(self, state: str) -> str:
        """The state assigning someone in ``state`` moves the post to; ``""``
        for none. Never out of a finished state and only along a declared
        transition, whatever the setting says (E002 reports such entries)."""
        target = str(self.assign_moves.get(state) or "")
        if not target or target == state or self.is_finished(state) or not self.rules_to(state, target):
            return ""
        return target

    def rules(self, from_state: str) -> list[Rule]:
        return list(self.transitions.get(from_state) or [])

    def allowed(self, from_state: str) -> list[str]:
        """Every target reachable from ``from_state`` by anyone, in order."""
        return list(dict.fromkeys(r.to for r in self.rules(from_state)))

    def rules_to(self, from_state: str, to_state: str) -> list[Rule]:
        return [r for r in self.rules(from_state) if r.to == to_state]

    def capabilities(self) -> set[str]:
        """Every capability that moves posts of this lifecycle somewhere."""
        caps = {r.capability for rules in self.transitions.values() for r in rules}
        caps.add(self.transition_capability)
        caps.discard("")
        return caps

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
    drafts: bool = False
    publish_capability: str = ""
    premoderation: bool = False
    categories: dict = field(default_factory=dict)
    category_required: bool = False
    audience: bool = False
    notify_important: str = ""
    notify_assigned: str = ""
    author_unpublish: str = "always"
    author_delete: str = "always"
    extra: str = "none"
    create_hook: object = ""
    extra_reader: object = ""
    reach_default: str = "author"
    reach_change: tuple = ()
    raw: dict = field(default_factory=dict, compare=False)

    def author_may(self, policy: str, post) -> bool:
        """``author_unpublish`` / ``author_delete`` for ``post`` now."""
        if policy == "never":
            return False
        if policy == "initial" and self.lifecycle is not None:
            return post.state == self.lifecycle.initial
        return True

    def category_label(self, key: str) -> str:
        return str((self.categories.get(key) or {}).get("label") or "")


def _reach_change_rules(raw) -> tuple[str, ...]:
    """``reach_change`` as a tuple of actors (``author`` /
    ``capability:<name>``); ``never``, empty or unreadable entries grant
    nothing (system check E001 names them)."""
    items = [raw] if isinstance(raw, str) else list(raw or []) if isinstance(raw, (list, tuple)) else []
    out = []
    for item in items:
        if not isinstance(item, str) or item == REACH_CHANGE_NEVER:
            continue
        if item == ACTOR_AUTHOR or (item.startswith(ACTOR_CAPABILITY_PREFIX)
                                    and len(item) > len(ACTOR_CAPABILITY_PREFIX)):
            out.append(item)
    return tuple(dict.fromkeys(out))


def normalize_categories(raw) -> dict:
    """``{key: {"label": ...}}`` from a dict or a list of keys."""
    if isinstance(raw, dict):
        return {str(k): dict(v or {}) for k, v in raw.items()}
    if isinstance(raw, (list, tuple)):
        return {str(k): {} for k in raw}
    return {}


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
    """The named lifecycle; ``None`` when unknown or a rule is unreadable
    (system check E002 names the rule)."""
    from .conf import posts_settings

    if not name:
        return None
    raw = dict(posts_settings.LIFECYCLES or {}).get(name)
    if not raw:
        return None
    due = raw.get("due_hours")
    default_cap = str(raw.get("transition_capability") or "")
    try:
        transitions = {
            str(src): [parse_rule(r, default_cap) for r in (rules or [])]
            for src, rules in dict(raw.get("transitions") or {}).items()
        }
    except InvalidRule:
        return None
    assign = str(raw.get("assign_capability") or default_cap)
    moves = raw.get("assign_moves") or {}
    return Lifecycle(
        name=name,
        initial=str(raw.get("initial") or ""),
        states=dict(raw.get("states") or {}),
        transitions=transitions,
        transition_capability=default_cap,
        due_hours=float(due) if due not in (None, "") else None,
        assign_capability=assign,
        assignee_capability=str(raw.get("assignee_capability") or assign),
        assign_moves={str(k): str(v) for k, v in dict(moves).items()} if isinstance(moves, dict) else {},
    )


def get_kind(name: str) -> Kind:
    policy = kind_policies().get(str(name or ""))
    if policy is None:
        raise UnknownKind(name)
    reach_default = str(policy.get("reach_default") or "")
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
        drafts=bool(policy.get("drafts", False)),
        publish_capability=str(policy.get("publish_capability") or ""),
        premoderation=bool(policy.get("premoderation", False)),
        categories=normalize_categories(policy.get("categories")),
        category_required=bool(policy.get("category_required", False)),
        audience=bool(policy.get("audience", False)),
        notify_important=str(policy.get("notify_important") or ""),
        notify_assigned=str(policy.get("notify_assigned") or ""),
        author_unpublish=str(policy.get("author_unpublish") or "always"),
        author_delete=str(policy.get("author_delete") or "always"),
        extra=str(policy.get("extra") or "none"),
        create_hook=policy.get("create_hook") or "",
        extra_reader=policy.get("extra_reader") or "",
        reach_default=reach_default if reach_default in REACHES else "author",
        reach_change=_reach_change_rules(policy.get("reach_change")),
        raw=policy,
    )


def kind_names() -> list[str]:
    return sorted(kind_policies())


__all__ = [
    "ACTOR_AUTHOR", "ACTOR_CAPABILITY_PREFIX", "AUTHOR_MOVE_POLICIES", "EDIT_POLICIES", "EXTRA_POLICIES", "NOTE_POLICIES", "REACHES",
    "REACH_CHANGE_NEVER", "READ_POLICIES", "TITLE_POLICIES", "InvalidRule", "Kind", "Lifecycle", "Rule", "UnknownKind", "get_kind",
    "kind_names", "kind_policies", "lifecycle",
]
