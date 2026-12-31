"""Django system checks for stapel-posts.

- E001  a ``KINDS`` policy holds an unknown value (``read``, ``reach_default``,
        ``reach_change`` included), names a lifecycle that ``LIFECYCLES``
        does not define, or a ``read: "post"`` kind's ``reach_change`` names
        a capability that is not one of its processing side.
- E002  a ``LIFECYCLES`` entry is inconsistent: ``initial`` not a state, a
        transition from/to an unknown state, a self-loop, a terminal state
        with outgoing transitions, an unreadable rule (an actor that is
        neither ``author`` nor ``capability:<name>``, a bare target with no
        ``transition_capability``), or an unsafe ``assign_moves`` entry: from
        or to an unknown state, from a finished or terminal state, not a
        declared transition, a transition that always requires a note (an
        assign move applies no note rule), or a chain (its target is another
        entry's source, so every reassignment there moves the post again).
- E003  ``MAX_IMAGES`` outside 0..100 or ``MAX_BODY_LENGTH`` outside 1..20000.
- E004  ``SCOPE_PROVIDER`` is not a ``ScopeProvider``.
- E005 / W002  the shipped single-scope provider in a deployment that has
        workspaces (error) or a standalone one (warning).
- E007  a kind's ``create_hook`` or ``extra_reader`` does not import or is
        not callable.
- E006  a kind with ``audience: True`` while ``AUDIENCE_RECIPIENTS`` is empty
        (every addressed write would answer 503).
- W001  ``DISCUSSION_FUNCTION`` is not reachable here: discussions answer 503.
- W003  the scope provider does not implement ``member_holds``: assigning a
        post answers 503 ``posts_assignee_unverifiable``.
- W004  the scope provider does not implement ``members_holding``: the
        assignee picker (``GET posts/<id>/assignees/``) answers 503
        ``posts_assignees_unavailable``.
- W006  a stapel-cdn is configured here and its ``cdn.ownership`` cannot be
        reached: images cannot be added to posts (503).
- W005  a kind with a lifecycle leaves ``author_unpublish`` /
        ``author_delete`` absent, None or blank: the default ``always`` lets its author withdraw a
        tracked post from the queue at any stage.
"""
from django.core import checks

from .models import BODY_COLUMN_MAX_LENGTH


@checks.register(checks.Tags.compatibility)
def check_kinds(app_configs, **kwargs):
    from .conf import posts_settings
    from .kinds import (
        AUTHOR_MOVE_POLICIES,
        EDIT_POLICIES,
        EXTRA_POLICIES,
        REACHES,
        READ_POLICIES,
        TITLE_POLICIES,
        get_kind,
        kind_policies,
    )

    lifecycles = dict(posts_settings.LIFECYCLES or {})
    findings = []
    for name, policy in kind_policies().items():
        problems = []
        if policy.get("title") not in TITLE_POLICIES:
            problems.append(f"title must be one of {TITLE_POLICIES}")
        if policy.get("read") not in READ_POLICIES:
            problems.append(f"read must be one of {READ_POLICIES}")
        if policy.get("reach_default") not in REACHES:
            problems.append(f"reach_default must be one of {REACHES}")
        kind = get_kind(name)
        problems += _reach_change_problems(policy.get("reach_change"), kind.reach_change)
        if policy.get("read") == "post":
            problems += _reach_change_lockout(kind)
        if policy.get("author_edits") not in EDIT_POLICIES:
            problems.append(f"author_edits must be one of {EDIT_POLICIES}")
        lc = policy.get("lifecycle") or ""
        if lc and lc not in lifecycles:
            problems.append(f"lifecycle {lc!r} is not in LIFECYCLES")
        if policy.get("read") in ("author", "post") and not (
                lc or policy.get("moderate_capability") or policy.get("publish_capability")):
            problems.append(f"read={policy.get('read')!r} needs a lifecycle, a moderate_capability or a "
                            "publish_capability, or nobody but the author can ever see it")
        if not isinstance(policy.get("categories") or {}, (dict, list, tuple)):
            problems.append("categories must be a dict {key: {label}} or a list of keys")
        if policy.get("category_required") and not policy.get("categories"):
            problems.append("category_required without categories")
        if policy.get("premoderation") and not policy.get("publish_capability"):
            problems.append("premoderation needs a publish_capability (who approves)")
        for key in ("author_unpublish", "author_delete"):
            if policy.get(key) not in AUTHOR_MOVE_POLICIES:
                problems.append(f"{key} must be one of {AUTHOR_MOVE_POLICIES}")
        if policy.get("extra") not in EXTRA_POLICIES:
            problems.append(f"extra must be one of {EXTRA_POLICIES}")
        elif policy.get("extra") != "none" and not policy.get("create_hook"):
            problems.append("extra needs a create_hook (posts never stores it)")
        for problem in problems:
            findings.append(checks.Error(
                f"STAPEL_POSTS['KINDS'][{name!r}]: {problem}.", id="stapel_posts.E001",
            ))
    return findings


def _reach_change_problems(raw, readable) -> list[str]:
    """``readable``: the actors the kind parsed out of ``raw``."""
    if raw in (None, "", "never"):
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return ["reach_change must be 'never', 'author', 'capability:<name>' or a list of the last two"]
    return [f"reach_change entry {item!r} is neither 'author' nor 'capability:<name>'"
            for item in raw if item not in readable]


def _processing_capabilities(kind) -> set[str]:
    """The capabilities whose holders are the kind's processing side
    (``access.is_processing_side``)."""
    caps = {kind.moderate_capability, kind.publish_capability}
    lc = kind.lifecycle
    if lc is not None:
        caps |= lc.capabilities() | {lc.assign_capability, lc.assignee_capability}
    caps.discard("")
    return caps


def _reach_change_lockout(kind) -> list[str]:
    """A ``reach_change`` capability whose holder is not on the processing
    side could narrow a post to ``author`` and lose the post with it."""
    from .kinds import ACTOR_CAPABILITY_PREFIX

    processing = _processing_capabilities(kind)
    return [f"reach_change {actor!r} is not a capability of the processing side "
            f"({sorted(processing)}): its holder could narrow a post to 'author' and lose it"
            for actor in kind.reach_change
            if actor.startswith(ACTOR_CAPABILITY_PREFIX)
            and actor[len(ACTOR_CAPABILITY_PREFIX):] not in processing]


@checks.register(checks.Tags.security)
def check_author_withdrawal(app_configs, **kwargs):
    from .conf import posts_settings

    findings = []
    for name, policy in dict(posts_settings.KINDS or {}).items():
        if not isinstance(policy, dict) or not policy.get("lifecycle"):
            continue
        # Absent, None or "" all mean the default "always".
        unset = [key for key in ("author_unpublish", "author_delete") if not policy.get(key)]
        if unset:
            findings.append(checks.Warning(
                f"STAPEL_POSTS['KINDS'][{name!r}] has a lifecycle and leaves {', '.join(unset)} at "
                "the default 'always': its author can unpublish or delete a tracked post and pull "
                "it out of the handlers' queue at any stage.",
                hint="Set author_unpublish / author_delete to 'initial' or 'never' (or 'always' to "
                     "keep it on purpose). The default for lifecycle kinds becomes 'initial' in 0.3.0.",
                id="stapel_posts.W005",
            ))
    return findings


@checks.register(checks.Tags.compatibility)
def check_hooks(app_configs, **kwargs):
    from .hooks import resolve
    from .kinds import kind_policies

    findings = []
    for name, policy in kind_policies().items():
        for key in ("create_hook", "extra_reader"):
            try:
                resolve(policy.get(key))
            except (ImportError, TypeError, ValueError) as exc:
                findings.append(checks.Error(
                    f"STAPEL_POSTS['KINDS'][{name!r}][{key!r}] is unusable: {exc}.",
                    hint="Point it at a callable (dotted path) or leave it empty.",
                    id="stapel_posts.E007",
                ))
    return findings


@checks.register(checks.Tags.compatibility)
def check_lifecycles(app_configs, **kwargs):
    from .conf import posts_settings

    from .kinds import InvalidRule, parse_rule

    findings = []
    for name, raw in dict(posts_settings.LIFECYCLES or {}).items():
        raw = raw or {}
        states = dict(raw.get("states") or {})
        default_cap = str(raw.get("transition_capability") or "")
        problems = []
        if raw.get("initial") not in states:
            problems.append("initial is not one of its states")
        for src, rules in dict(raw.get("transitions") or {}).items():
            if src not in states:
                problems.append(f"transition from unknown state {src!r}")
            elif (states.get(src) or {}).get("terminal") and rules:
                problems.append(f"terminal state {src!r} has outgoing transitions")
            for raw_rule in rules or []:
                try:
                    rule = parse_rule(raw_rule, default_cap)
                except InvalidRule as exc:
                    problems.append(f"from {src!r}: {exc}")
                    continue
                if rule.to not in states:
                    problems.append(f"transition to unknown state {rule.to!r}")
                elif rule.to == src:
                    problems.append(f"self-loop on {src!r}")
        moves = raw.get("assign_moves") or {}
        if not isinstance(moves, dict):
            problems.append("assign_moves must be a dict {from state: to state}")
            moves = {}
        transitions = dict(raw.get("transitions") or {})
        for src, dst in moves.items():
            problems += _assign_move_problems(src, dst, states, transitions, moves, default_cap)
        for problem in problems:
            findings.append(checks.Error(
                f"STAPEL_POSTS['LIFECYCLES'][{name!r}]: {problem}.", id="stapel_posts.E002",
            ))
    return findings


def _assign_move_problems(src, dst, states: dict, transitions: dict, moves: dict, default_cap: str) -> list[str]:
    """One ``assign_moves`` entry: from a live state, along a declared
    transition whose note rules an assignment does not need to meet, and
    not into another entry's ``from`` (a reassignment there would advance
    the post again)."""
    from .kinds import InvalidRule, parse_rule

    if src not in states:
        return [f"assign_moves from unknown state {src!r}"]
    if dst not in states:
        return [f"assign_moves to unknown state {dst!r}"]
    if dst == src:
        return [f"assign_moves self-loop on {src!r}"]
    problems = []
    meta = states.get(src) or {}
    if meta.get("terminal") or meta.get("finished"):
        problems.append(f"assign_moves from {src!r}, a finished or terminal state: "
                        "assigning someone must not reopen the work")
    rules = []
    for raw_rule in transitions.get(src) or []:
        try:
            rule = parse_rule(raw_rule, default_cap)
        except InvalidRule:
            continue
        if rule.to == dst:
            rules.append(rule)
    if not rules:
        problems.append(f"assign_moves {src!r} -> {dst!r} is not a declared transition")
    elif all(r.note == "required" for r in rules):
        problems.append(f"assign_moves {src!r} -> {dst!r}: every transition there requires a note, "
                        "and an assign move carries none")
    if dst in moves:
        problems.append(f"assign_moves chain {src!r} -> {dst!r} -> {moves[dst]!r}: every reassignment "
                        f"in {dst!r} would move the post again")
    return problems


@checks.register(checks.Tags.compatibility)
def check_bounds(app_configs, **kwargs):
    from .conf import posts_settings

    findings = []
    bounds = {"MAX_IMAGES": (0, 100), "MAX_BODY_LENGTH": (1, BODY_COLUMN_MAX_LENGTH)}
    for key, (low, high) in bounds.items():
        try:
            value = int(getattr(posts_settings, key))
        except (TypeError, ValueError):
            value = low - 1
        if not low <= value <= high:
            findings.append(checks.Error(
                f"STAPEL_POSTS[{key!r}] must be an integer in {low}..{high}.",
                id="stapel_posts.E003",
            ))
    return findings


@checks.register(checks.Tags.security)
def check_scope_provider(app_configs, **kwargs):
    from stapel_core.django.scope import check_shipped_scope_provider

    from .conf import posts_settings
    from .scope import DefaultScopeProvider, ScopeProvider

    provider = posts_settings.SCOPE_PROVIDER
    target = provider if isinstance(provider, type) else type(provider)
    if not (isinstance(target, type) and issubclass(target, ScopeProvider)):
        return [checks.Error(
            "STAPEL_POSTS['SCOPE_PROVIDER'] must be a ScopeProvider subclass.",
            id="stapel_posts.E004",
        )]
    return check_shipped_scope_provider(
        setting="STAPEL_POSTS['SCOPE_PROVIDER']",
        provider=provider,
        shipped_cls=DefaultScopeProvider,
        error_id="stapel_posts.E005",
        warning_id="stapel_posts.W002",
        isolates="post",
    )


@checks.register(checks.Tags.compatibility)
def check_audience(app_configs, **kwargs):
    from .conf import posts_settings
    from .kinds import kind_policies

    if posts_settings.AUDIENCE_RECIPIENTS:
        return []
    return [
        checks.Error(
            f"STAPEL_POSTS['KINDS'][{name!r}] has audience=True but AUDIENCE_RECIPIENTS is empty: "
            "addressed posts cannot be validated.",
            hint="Point AUDIENCE_RECIPIENTS (and AUDIENCE_RESOLVER) at the host's audience Functions.",
            id="stapel_posts.E006",
        )
        for name, policy in kind_policies().items() if policy.get("audience")
    ]


@checks.register(checks.Tags.compatibility)
def check_assignment(app_configs, **kwargs):
    from .conf import posts_settings
    from .scope import ScopeProvider

    provider = posts_settings.SCOPE_PROVIDER
    target = provider if isinstance(provider, type) else type(provider)
    if not (isinstance(target, type) and issubclass(target, ScopeProvider)):
        return []
    if not posts_settings.LIFECYCLES:
        return []
    findings = []
    if target.member_holds is ScopeProvider.member_holds:
        findings.append(checks.Warning(
            "STAPEL_POSTS['SCOPE_PROVIDER'] does not implement member_holds(scope_key, user_id, "
            "capability): assigning a post will answer error.503.posts_assignee_unverifiable.",
            id="stapel_posts.W003",
        ))
    if target.members_holding is ScopeProvider.members_holding:
        findings.append(checks.Warning(
            "STAPEL_POSTS['SCOPE_PROVIDER'] does not implement members_holding(scope_key, "
            "capability, limit): GET posts/<id>/assignees/ will answer "
            "error.503.posts_assignees_unavailable and clients cannot offer assignees.",
            id="stapel_posts.W004",
        ))
    return findings


@checks.register(checks.Tags.compatibility)
def check_discussion(app_configs, **kwargs):
    from stapel_core.comm import function_unreachable_reason

    from .conf import posts_settings

    name = str(posts_settings.DISCUSSION_FUNCTION or "")
    if not name:
        return []
    reason = function_unreachable_reason(name)
    if reason:
        return [checks.Warning(
            f"The discussion Function {name!r} is not reachable here ({reason}). "
            "POST posts/<id>/discussion/ will answer error.503.posts_discussion_unavailable.",
            hint="Install stapel-chat >= 0.13.0 (chat.open_subject_room) and register the "
                 "'post' subject type, or set DISCUSSION_FUNCTION to '' to turn discussions off.",
            id="stapel_posts.W001",
        )]
    return []


@checks.register(checks.Tags.security)
def check_image_ownership(app_configs, **kwargs):
    """W006. Decided for ``inprocess`` and ``http``; over a bus nothing at boot
    can see the provider, and the WARNING of the refused write is the signal."""
    from stapel_core.comm import function_unreachable_reason

    from .services.media import OWNERSHIP_FUNCTION, cdn_configured

    reason = function_unreachable_reason(OWNERSHIP_FUNCTION)
    if not reason or not cdn_configured():
        return []
    return [checks.Warning(
        f"{OWNERSHIP_FUNCTION} is not reachable here ({reason}). Adding an image to a post will "
        "answer error.503.posts_image_unavailable.",
        hint="Upgrade stapel-cdn to >= 0.31.0 and, over http, route cdn.ownership like "
             "cdn.describe_many.",
        id="stapel_posts.W006",
    )]
