"""Settings namespace for stapel-posts.

All configuration is read through ``posts_settings`` (lazily, at call time).
Resolution order per key: ``settings.STAPEL_POSTS`` dict -> flat Django
setting of the same name -> environment variable -> default below.

Posts are short articles in a scope (a workspace, a tenant, ``""`` for a
single-tenant host). What a post IS — who may write it, whether it needs a
title, whether it has a lifecycle — is its KIND (``KINDS``, an open registry
merged over the built-in ``post``). A lifecycle (``LIFECYCLES``) is data:
states, allowed transitions, who may move a post, a due time. Who is in a
scope and what they may do is the host's answer, through ``SCOPE_PROVIDER``.
Discussion is a chat room about the post, opened by name
(``DISCUSSION_FUNCTION``); this module never imports chat.
"""
from stapel_core.conf import AppSettings

#: The built-in kind: any scope member writes, title optional, no lifecycle.
BUILTIN_KINDS = {
    "post": {
        # Capability the scope provider is asked for; "" = any scope member.
        "write_capability": "",
        # Capability that may delete or edit someone else's post; "" = nobody.
        "moderate_capability": "",
        # "required" | "optional" | "none".
        "title": "optional",
        # Name of a LIFECYCLES entry, or "" for none.
        "lifecycle": "",
        # "scope": every scope member reads; "author": the author and the
        # holders of the lifecycle's transition capability (or of
        # moderate_capability) only.
        "read": "scope",
        # "always": the author edits while published; "initial": only while
        # the post sits in its lifecycle's initial state; "never".
        "author_edits": "always",
        # Whether POST posts/<id>/discussion may open a chat room.
        "discussion": True,
        # Notification types sent to the author on a state change ("" = none).
        "notify_state_change": "posts.state_changed",
    },
}

#: AppSettings-shaped literal dict: a top-level DEFAULTS lets the
#: capabilities.json emitter introspect axis keys/kinds.
DEFAULTS = {
    # MERGE registry {kind: policy | None} over BUILTIN_KINDS; a policy is
    # completed from the built-in "post" policy key by key.
    "KINDS": {},
    # REPLACE registry {name: {initial, states: {name: {label, terminal?}},
    # transitions: {from: [to, ...]}, transition_capability, due_hours?}}.
    "LIFECYCLES": {},
    # Dotted path to a ScopeProvider (resolve / can_read / has_capability).
    "SCOPE_PROVIDER": "stapel_posts.scope.DefaultScopeProvider",
    # Axis: may a stapel-auth guest row write? True -> write_requires_account.
    "WRITE_REQUIRES_ACCOUNT": True,
    # Images (opaque CDN refs) per post.
    "MAX_IMAGES": 10,
    # Body ceiling in characters (the column holds up to 20000).
    "MAX_BODY_LENGTH": 10000,
    # Comm Function that gets-or-creates the room about a subject; "" turns
    # discussions off (503 discussion_unavailable).
    "DISCUSSION_FUNCTION": "chat.open_subject_room",
    # The subject_type the host registered for posts in its chat.
    "DISCUSSION_SUBJECT_TYPE": "post",
    # Author cards, batched per page ({user_ids} -> {profiles, missing});
    # "" disables (cards render null).
    "CARDS_FUNCTION": "profiles.public_cards",
    # Image render metadata ({refs} -> {items, missing}); "" disables.
    "MEDIA_FUNCTION": "cdn.describe_many",
    # Best-effort notifications (state changes to the author).
    "NOTIFY": True,
    # "{post_id}" template for notification and moderation links; "" = none.
    "POST_URL_TEMPLATE": "",
}

posts_settings = AppSettings(
    "STAPEL_POSTS",
    defaults=DEFAULTS,
    import_strings=("SCOPE_PROVIDER",),
)

__all__ = ["BUILTIN_KINDS", "DEFAULTS", "posts_settings"]
