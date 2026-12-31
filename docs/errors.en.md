# Errors — English

`83` error keys. Canonical texts live in the code (`register_service_errors`); localized texts in `translations/errors.en.json`.

| Code | Status | Params | Remediation | Text |
|---|---|---|---|---|
| `error.400.bad_request` | 400 | — | `fix_input` | Bad request |
| `error.400.captcha_invalid` | 400 | — | `retry` | Captcha verification failed. Please try again. |
| `error.400.captcha_required` | 400 | — | `retry` | Captcha token is required. |
| `error.400.expected_account_invalid` | 400 | — | `bug` | The expected account is not a valid account id |
| `error.400.expected_list` | 400 | — | `fix_input` | Expected a list of items |
| `error.400.field.blank` | 400 | `field` | `fix_input` | {field} may not be blank |
| `error.400.field.does_not_exist` | 400 | `field` | `fix_input` | {field} does not exist |
| `error.400.field.invalid` | 400 | `field` | `fix_input` | {field} is invalid |
| `error.400.field.invalid_choice` | 400 | `field` | `fix_input` | {field} is not a valid choice |
| `error.400.field.max_length` | 400 | `field`, `max_length` | `fix_input` | {field} must be at most {max_length} characters |
| `error.400.field.max_value` | 400 | `field`, `max_value` | `fix_input` | {field} must be at most {max_value} |
| `error.400.field.min_length` | 400 | `field`, `min_length` | `fix_input` | {field} must be at least {min_length} characters |
| `error.400.field.min_value` | 400 | `field`, `min_value` | `fix_input` | {field} must be at least {min_value} |
| `error.400.field.null` | 400 | `field` | `fix_input` | {field} may not be null |
| `error.400.field.required` | 400 | `field` | `fix_input` | {field} is required |
| `error.400.field.unique` | 400 | `field` | `fix_input` | {field} must be unique |
| `error.400.invalid_ad_id` | 400 | — | `fix_input` | Invalid advertisement ID |
| `error.400.posts_assignee_invalid` | 400 | — | `fix_input` | This person cannot be assigned here |
| `error.400.posts_audience_invalid` | 400 | `keys` | `fix_input` | Unknown recipients: {keys} |
| `error.400.posts_audience_not_allowed` | 400 | — | `fix_input` | This kind of post cannot be addressed to a group |
| `error.400.posts_body_too_long` | 400 | `max` | `fix_input` | The text is longer than {max} characters |
| `error.400.posts_category_required` | 400 | — | `fix_input` | Choose a category |
| `error.400.posts_category_unknown` | 400 | `category` | `fix_input` | Unknown category {category} |
| `error.400.posts_cover_not_an_image` | 400 | — | `fix_input` | The cover must be one of the post's images |
| `error.400.posts_empty_post` | 400 | — | `fix_input` | A post needs a title, text or at least one image |
| `error.400.posts_expires_in_past` | 400 | — | `fix_input` | The relevance date must be in the future |
| `error.400.posts_extra_not_allowed` | 400 | — | `fix_input` | This kind of post takes no additional data |
| `error.400.posts_extra_required` | 400 | — | `fix_input` | This kind of post needs additional data |
| `error.400.posts_extra_too_large` | 400 | `max` | `fix_input` | The additional data is larger than {max} bytes |
| `error.400.posts_image_ref_invalid` | 400 | — | `fix_input` | This image is not a valid upload reference |
| `error.400.posts_no_lifecycle` | 400 | — | `fix_input` | This kind of post has no status to change |
| `error.400.posts_note_required` | 400 | — | `fix_input` | Give a reason for this change |
| `error.400.posts_reach_invalid` | 400 | — | `fix_input` | Choose who reads the post: the whole space or only its handlers |
| `error.400.posts_reach_not_allowed` | 400 | — | `fix_input` | Who reads this kind of post is not chosen per post |
| `error.400.posts_status_not_allowed` | 400 | `status` | `fix_input` | A post of this kind cannot be saved as {status} |
| `error.400.posts_title_not_allowed` | 400 | — | `fix_input` | This kind of post has no title |
| `error.400.posts_title_required` | 400 | — | `fix_input` | This kind of post needs a title |
| `error.400.posts_too_many_images` | 400 | `max` | `fix_input` | A post carries at most {max} images |
| `error.400.posts_unknown_kind` | 400 | — | `fix_input` | Unknown kind of post |
| `error.400.too_many_ids` | 400 | `requested`, `limit` | `fix_input` | Too many ids: {requested} requested, at most {limit} per batch request |
| `error.400.validation_error` | 400 | — | `fix_input` | Validation error |
| `error.400.verification_failed` | 400 | — | `verify` | Verification failed |
| `error.400.verification_invalid_factor` | 400 | — | `verify` | This verification factor is not available |
| `error.401.unauthorized` | 401 | — | `reauthenticate` | Authentication required |
| `error.402.payment_required` | 402 | — | `retry` | Payment required |
| `error.403.delegation_scope` | 403 | — | `bug` | This delegated access does not cover this request |
| `error.403.forbidden` | 403 | — | `retry` | You do not have permission to perform this action |
| `error.403.network_blocked` | 403 | — | `contact_support` | Requests from this network are not allowed |
| `error.403.posts_forbidden` | 403 | — | `retry` | You may not do this here |
| `error.403.posts_image_not_owned` | 403 | — | `retry` | Attach files you uploaded yourself |
| `error.403.posts_write_requires_account` | 403 | — | `reauthenticate` | Sign in to post |
| `error.403.verification_enrollment_required` | 403 | — | `verify` | Verification factor enrollment required |
| `error.403.verification_required` | 403 | — | `verify` | Additional verification required |
| `error.404.ad_not_found` | 404 | — | `retry` | Listing not found |
| `error.404.not_found` | 404 | — | `retry` | Requested resource not found |
| `error.404.posts_post_not_found` | 404 | — | `retry` | Post not found |
| `error.404.verification_challenge_not_found` | 404 | — | `verify` | Verification challenge not found or expired |
| `error.405.method_not_allowed` | 405 | — | `retry` | Method not allowed |
| `error.406.not_acceptable` | 406 | — | `retry` | Not acceptable |
| `error.408.request_timeout` | 408 | — | `retry` | Request timeout |
| `error.409.account_mismatch` | 409 | — | `reauthenticate` | This request was made for an account that is not signed in here |
| `error.409.conflict` | 409 | — | `fix_input` | Resource already exists |
| `error.409.posts_client_key_reused` | 409 | — | `fix_input` | This request key was already used elsewhere; send a new one |
| `error.409.posts_not_assignable` | 409 | — | `fix_input` | Only a published post can be assigned |
| `error.409.posts_not_editable` | 409 | — | `fix_input` | This post can no longer be edited |
| `error.409.posts_state_conflict` | 409 | `state` | `retry` | The status has changed meanwhile; it is now {state} |
| `error.409.posts_status_move_not_allowed` | 409 | `from_status`, `to_status` | `fix_input` | The publication cannot change from {from_status} to {to_status} |
| `error.409.posts_transition_not_allowed` | 409 | `from_state`, `to_state` | `fix_input` | The status cannot change from {from_state} to {to_state} |
| `error.410.gone` | 410 | — | `retry` | Resource has been permanently removed |
| `error.413.payload_too_large` | 413 | — | `retry` | Request body is too large |
| `error.415.unsupported_media_type` | 415 | — | `retry` | Unsupported media type |
| `error.422.unprocessable_entity` | 422 | — | `wait_and_retry` | Unprocessable entity |
| `error.423.locked` | 423 | — | `wait_and_retry` | Resource is locked |
| `error.423.verification_locked` | 423 | — | `wait_and_retry` | Too many failed attempts — verification locked |
| `error.429.rate_limit` | 429 | `retry_after_display`, `retry_after`, `retry_after_minutes` | `wait_and_retry` | Too many attempts. Try again in {retry_after_display} ({retry_after} s, about {retry_after_minutes} min). |
| `error.429.too_many_requests` | 429 | — | `wait_and_retry` | Too many requests. Please try again later. |
| `error.500.internal` | 500 | — | `contact_support` | Something went wrong |
| `error.503.mandate_unavailable` | 503 | — | `retry` | Cannot verify workspace mandate right now |
| `error.503.posts_assignee_unverifiable` | 503 | — | `wait_and_retry` | The assignee cannot be checked right now; try again shortly |
| `error.503.posts_assignees_unavailable` | 503 | — | `contact_support` | The list of people who can be assigned is not available here |
| `error.503.posts_audience_unavailable` | 503 | — | `wait_and_retry` | Recipients cannot be checked right now; try again shortly |
| `error.503.posts_discussion_unavailable` | 503 | — | `wait_and_retry` | Discussion is temporarily unavailable; try again shortly |
| `error.503.posts_image_unavailable` | 503 | — | `wait_and_retry` | Files cannot be checked right now; try again shortly |
