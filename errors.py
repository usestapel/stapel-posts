"""i18n error keys of stapel-posts.

Only ``error.<status>.<slug>`` keys leave this package — human-readable
strings are translations, never literals in responses.
"""
from stapel_core.django.api.errors import register_service_errors

ERR_400_IMAGE_REF_INVALID = "error.400.posts_image_ref_invalid"
ERR_400_TOO_MANY_IMAGES = "error.400.posts_too_many_images"
ERR_400_COVER_NOT_AN_IMAGE = "error.400.posts_cover_not_an_image"
ERR_400_BODY_TOO_LONG = "error.400.posts_body_too_long"
ERR_400_TITLE_REQUIRED = "error.400.posts_title_required"
ERR_400_TITLE_NOT_ALLOWED = "error.400.posts_title_not_allowed"
ERR_400_EMPTY_POST = "error.400.posts_empty_post"
ERR_400_UNKNOWN_KIND = "error.400.posts_unknown_kind"
ERR_400_NO_LIFECYCLE = "error.400.posts_no_lifecycle"
ERR_403_WRITE_REQUIRES_ACCOUNT = "error.403.posts_write_requires_account"
ERR_403_FORBIDDEN = "error.403.posts_forbidden"
ERR_403_IMAGE_NOT_OWNED = "error.403.posts_image_not_owned"
ERR_404_POST_NOT_FOUND = "error.404.posts_post_not_found"
ERR_409_TRANSITION_NOT_ALLOWED = "error.409.posts_transition_not_allowed"
ERR_409_NOT_EDITABLE = "error.409.posts_not_editable"
ERR_503_DISCUSSION_UNAVAILABLE = "error.503.posts_discussion_unavailable"
ERR_503_IMAGE_UNAVAILABLE = "error.503.posts_image_unavailable"
ERR_400_CATEGORY_REQUIRED = "error.400.posts_category_required"
ERR_400_CATEGORY_UNKNOWN = "error.400.posts_category_unknown"
ERR_400_AUDIENCE_NOT_ALLOWED = "error.400.posts_audience_not_allowed"
ERR_400_AUDIENCE_INVALID = "error.400.posts_audience_invalid"
ERR_400_EXPIRES_IN_PAST = "error.400.posts_expires_in_past"
ERR_400_STATUS_NOT_ALLOWED = "error.400.posts_status_not_allowed"
ERR_400_NOTE_REQUIRED = "error.400.posts_note_required"
ERR_400_ASSIGNEE_INVALID = "error.400.posts_assignee_invalid"
ERR_409_STATUS_MOVE_NOT_ALLOWED = "error.409.posts_status_move_not_allowed"
ERR_409_STATE_CONFLICT = "error.409.posts_state_conflict"
ERR_503_AUDIENCE_UNAVAILABLE = "error.503.posts_audience_unavailable"
ERR_503_ASSIGNEE_UNVERIFIABLE = "error.503.posts_assignee_unverifiable"
ERR_409_NOT_ASSIGNABLE = "error.409.posts_not_assignable"
ERR_503_ASSIGNEES_UNAVAILABLE = "error.503.posts_assignees_unavailable"
ERR_400_EXTRA_NOT_ALLOWED = "error.400.posts_extra_not_allowed"
ERR_400_EXTRA_REQUIRED = "error.400.posts_extra_required"
ERR_400_EXTRA_TOO_LARGE = "error.400.posts_extra_too_large"
ERR_409_CLIENT_KEY_REUSED = "error.409.posts_client_key_reused"
ERR_400_REACH_INVALID = "error.400.posts_reach_invalid"
ERR_400_REACH_NOT_ALLOWED = "error.400.posts_reach_not_allowed"

STAPEL_POSTS_ERRORS = {
    ERR_400_IMAGE_REF_INVALID: "This image is not a valid upload reference",
    ERR_400_TOO_MANY_IMAGES: "A post carries at most {max} images",
    ERR_400_COVER_NOT_AN_IMAGE: "The cover must be one of the post's images",
    ERR_400_BODY_TOO_LONG: "The text is longer than {max} characters",
    ERR_400_TITLE_REQUIRED: "This kind of post needs a title",
    ERR_400_TITLE_NOT_ALLOWED: "This kind of post has no title",
    ERR_400_EMPTY_POST: "A post needs a title, text or at least one image",
    ERR_400_UNKNOWN_KIND: "Unknown kind of post",
    ERR_400_NO_LIFECYCLE: "This kind of post has no status to change",
    ERR_403_WRITE_REQUIRES_ACCOUNT: "Sign in to post",
    ERR_403_FORBIDDEN: "You may not do this here",
    ERR_403_IMAGE_NOT_OWNED: "Attach files you uploaded yourself",
    ERR_404_POST_NOT_FOUND: "Post not found",
    ERR_409_TRANSITION_NOT_ALLOWED: "The status cannot change from {from_state} to {to_state}",
    ERR_409_NOT_EDITABLE: "This post can no longer be edited",
    ERR_503_DISCUSSION_UNAVAILABLE: "Discussion is temporarily unavailable; try again shortly",
    ERR_503_IMAGE_UNAVAILABLE: "Files cannot be checked right now; try again shortly",
    ERR_400_CATEGORY_REQUIRED: "Choose a category",
    ERR_400_CATEGORY_UNKNOWN: "Unknown category {category}",
    ERR_400_AUDIENCE_NOT_ALLOWED: "This kind of post cannot be addressed to a group",
    ERR_400_AUDIENCE_INVALID: "Unknown recipients: {keys}",
    ERR_400_EXPIRES_IN_PAST: "The relevance date must be in the future",
    ERR_400_STATUS_NOT_ALLOWED: "A post of this kind cannot be saved as {status}",
    ERR_400_NOTE_REQUIRED: "Give a reason for this change",
    ERR_400_ASSIGNEE_INVALID: "This person cannot be assigned here",
    ERR_409_STATUS_MOVE_NOT_ALLOWED: "The publication cannot change from {from_status} to {to_status}",
    ERR_409_STATE_CONFLICT: "The status has changed meanwhile; it is now {state}",
    ERR_503_AUDIENCE_UNAVAILABLE: "Recipients cannot be checked right now; try again shortly",
    ERR_503_ASSIGNEE_UNVERIFIABLE: "The assignee cannot be checked right now; try again shortly",
    ERR_409_NOT_ASSIGNABLE: "Only a published post can be assigned",
    ERR_503_ASSIGNEES_UNAVAILABLE: "The list of people who can be assigned is not available here",
    ERR_400_EXTRA_NOT_ALLOWED: "This kind of post takes no additional data",
    ERR_400_EXTRA_REQUIRED: "This kind of post needs additional data",
    ERR_400_EXTRA_TOO_LARGE: "The additional data is larger than {max} bytes",
    ERR_409_CLIENT_KEY_REUSED: "This request key was already used elsewhere; send a new one",
    ERR_400_REACH_INVALID: "Choose who reads the post: the whole space or only its handlers",
    ERR_400_REACH_NOT_ALLOWED: "Who reads this kind of post is not chosen per post",
}

#: Explicit remediation where the status heuristic would mislead.
STAPEL_POSTS_REMEDIATION = {
    ERR_403_WRITE_REQUIRES_ACCOUNT: "reauthenticate",
    ERR_503_DISCUSSION_UNAVAILABLE: "wait_and_retry",
    ERR_503_IMAGE_UNAVAILABLE: "wait_and_retry",
    ERR_503_AUDIENCE_UNAVAILABLE: "wait_and_retry",
    ERR_503_ASSIGNEE_UNVERIFIABLE: "wait_and_retry",
    ERR_503_ASSIGNEES_UNAVAILABLE: "contact_support",
    ERR_409_STATE_CONFLICT: "retry",
}

register_service_errors(STAPEL_POSTS_ERRORS, remediation=STAPEL_POSTS_REMEDIATION)

__all__ = ["STAPEL_POSTS_ERRORS"] + [name for name in dir() if name.startswith("ERR_")]
