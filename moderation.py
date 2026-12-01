"""The moderation seam of stapel-posts — one target type, registered openly.

stapel-moderation ships an EMPTY target registry and learns what a post is
from whoever knows. This module serves its own content
(``posts.moderation_content``) and applies verdicts to itself
(``actions.handle_moderation_completed``: ``rejected`` -> ``blocked``,
``approved`` on a blocked post -> its status before the block), so it registers the
target when stapel-moderation is installed.

**Optional in both directions.** stapel-moderation is not a dependency of
this package; without it nothing here runs. A host that already declared
the type (settings or runtime) keeps ITS policy — fill the gap, never
overrule the host. ``MODERATION_TARGET_TYPE = ""`` turns registration off.

The queue is per scope through the content function's ``scope_key``; a
kind's own editorial gate (``premoderation`` -> ``pending_moderation``) is
not this queue: it is the kind's publishers deciding, not a complaint.
"""
from __future__ import annotations

#: The content function serving a post (``functions.py``).
CONTENT_FUNCTION = "posts.moderation_content"

#: Policy registered for the target type. A host overrides any of it by
#: declaring the type itself.
TARGET_POLICY: dict = {
    # A published post is live while a complaint is reviewed.
    "gate": "post",
    # Cases are opened by REPORTS; a case per post would screen every post.
    "intake_events": [],
    "id_field": "post_id",
    "content_function": CONTENT_FUNCTION,
    # actions.handle_moderation_completed applies it.
    "verdict_event": "moderation.completed",
    "notification_types": {},
    # The universal taxonomy minus the codes about goods and offers.
    "reasons": [
        "spam", "offensive", "harassment", "fraud", "illegal", "adult", "personal_data", "other",
    ],
}


def moderation_installed() -> bool:
    from importlib.util import find_spec

    try:
        return find_spec("stapel_moderation") is not None
    except (ImportError, ValueError):  # pragma: no cover - defensive
        return False


def register_moderation_target() -> bool:
    """Register the target type unless somebody already did; True when this
    call put it in the registry. Called from ``apps.ready()``; idempotent."""
    from .conf import posts_settings

    name = str(posts_settings.MODERATION_TARGET_TYPE or "")
    if not name or not moderation_installed():
        return False

    from stapel_moderation.registry import get_target_types, register_target_type

    if name in get_target_types():
        return False
    register_target_type(name, dict(TARGET_POLICY))
    return True


__all__ = ["CONTENT_FUNCTION", "TARGET_POLICY", "moderation_installed", "register_moderation_target"]
