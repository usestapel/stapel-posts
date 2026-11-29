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
ERR_404_POST_NOT_FOUND = "error.404.posts_post_not_found"
ERR_409_TRANSITION_NOT_ALLOWED = "error.409.posts_transition_not_allowed"
ERR_409_NOT_EDITABLE = "error.409.posts_not_editable"
ERR_503_DISCUSSION_UNAVAILABLE = "error.503.posts_discussion_unavailable"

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
    ERR_404_POST_NOT_FOUND: "Post not found",
    ERR_409_TRANSITION_NOT_ALLOWED: "The status cannot change from {from_state} to {to_state}",
    ERR_409_NOT_EDITABLE: "This post can no longer be edited",
    ERR_503_DISCUSSION_UNAVAILABLE: "Discussion is temporarily unavailable; try again shortly",
}

#: Explicit remediation where the status heuristic would mislead.
STAPEL_POSTS_REMEDIATION = {
    ERR_403_WRITE_REQUIRES_ACCOUNT: "reauthenticate",
    ERR_503_DISCUSSION_UNAVAILABLE: "wait_and_retry",
}

register_service_errors(STAPEL_POSTS_ERRORS, remediation=STAPEL_POSTS_REMEDIATION)

__all__ = ["STAPEL_POSTS_ERRORS"] + [name for name in dir() if name.startswith("ERR_")]
