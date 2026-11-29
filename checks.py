"""Django system checks for stapel-posts.

- E001  a ``KINDS`` policy holds an unknown value or names a lifecycle that
        ``LIFECYCLES`` does not define.
- E002  a ``LIFECYCLES`` entry is inconsistent: ``initial`` not a state, a
        transition from/to an unknown state, a terminal state with outgoing
        transitions, or no ``transition_capability``.
- E003  ``MAX_IMAGES`` outside 0..100 or ``MAX_BODY_LENGTH`` outside 1..20000.
- E004  ``SCOPE_PROVIDER`` is not a ``ScopeProvider``.
- E005 / W002  the shipped single-scope provider in a deployment that has
        workspaces (error) or a standalone one (warning).
- W001  ``DISCUSSION_FUNCTION`` is not reachable here: discussions answer 503.
"""
from django.core import checks

from .models import BODY_COLUMN_MAX_LENGTH


@checks.register(checks.Tags.compatibility)
def check_kinds(app_configs, **kwargs):
    from .conf import posts_settings
    from .kinds import EDIT_POLICIES, READ_POLICIES, TITLE_POLICIES, kind_policies

    lifecycles = dict(posts_settings.LIFECYCLES or {})
    findings = []
    for name, policy in kind_policies().items():
        problems = []
        if policy.get("title") not in TITLE_POLICIES:
            problems.append(f"title must be one of {TITLE_POLICIES}")
        if policy.get("read") not in READ_POLICIES:
            problems.append(f"read must be one of {READ_POLICIES}")
        if policy.get("author_edits") not in EDIT_POLICIES:
            problems.append(f"author_edits must be one of {EDIT_POLICIES}")
        lc = policy.get("lifecycle") or ""
        if lc and lc not in lifecycles:
            problems.append(f"lifecycle {lc!r} is not in LIFECYCLES")
        if policy.get("read") == "author" and not (lc or policy.get("moderate_capability")):
            problems.append("read='author' needs a lifecycle or a moderate_capability, "
                            "or nobody but the author can ever see it")
        for problem in problems:
            findings.append(checks.Error(
                f"STAPEL_POSTS['KINDS'][{name!r}]: {problem}.", id="stapel_posts.E001",
            ))
    return findings


@checks.register(checks.Tags.compatibility)
def check_lifecycles(app_configs, **kwargs):
    from .conf import posts_settings

    findings = []
    for name, raw in dict(posts_settings.LIFECYCLES or {}).items():
        raw = raw or {}
        states = dict(raw.get("states") or {})
        problems = []
        if raw.get("initial") not in states:
            problems.append("initial is not one of its states")
        for src, targets in dict(raw.get("transitions") or {}).items():
            if src not in states:
                problems.append(f"transition from unknown state {src!r}")
            elif (states.get(src) or {}).get("terminal") and targets:
                problems.append(f"terminal state {src!r} has outgoing transitions")
            for dst in targets or []:
                if dst not in states:
                    problems.append(f"transition to unknown state {dst!r}")
        if not raw.get("transition_capability"):
            problems.append("transition_capability is empty, so nobody can move a post")
        for problem in problems:
            findings.append(checks.Error(
                f"STAPEL_POSTS['LIFECYCLES'][{name!r}]: {problem}.", id="stapel_posts.E002",
            ))
    return findings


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
