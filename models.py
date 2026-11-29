"""Models of stapel-posts.

Users are referenced by ``author_id`` / ``actor_id`` (``str(user.pk)``),
never a foreign key into another module. Images are opaque CDN refs
(``<kind>/<hash>``). The scope is an opaque ``scope_key`` the host's
``SCOPE_PROVIDER`` owns — no foreign key to a workspace.
"""
from __future__ import annotations

from django.db import models
from stapel_core.access import access

USER_ID_MAX_LENGTH = 64
SCOPE_KEY_MAX_LENGTH = 255
KIND_MAX_LENGTH = 32
STATE_MAX_LENGTH = 32
TITLE_MAX_LENGTH = 200
BODY_COLUMN_MAX_LENGTH = 20000
IMAGE_REF_MAX_LENGTH = 255
NOTE_MAX_LENGTH = 1000


class ContentStatus(models.TextChoices):
    PUBLISHED = "published", "Published"
    BLOCKED = "blocked", "Blocked"
    DELETED = "deleted", "Deleted"


@access.standard
class Post(models.Model):
    """One short article in a scope: optional title, text, images, a cover.

    ``state`` is the lifecycle state when the post's kind has a lifecycle,
    blank otherwise; it moves only through ``services.posts.transition``,
    which writes a ``PostStateChange`` row in the same transaction.
    """

    scope_key = models.CharField(
        max_length=SCOPE_KEY_MAX_LENGTH, blank=True, default="",
        help_text="Opaque host scope (workspace id, tenant, '' for one scope).",
    )
    kind = models.CharField(max_length=KIND_MAX_LENGTH, help_text="A KINDS entry.")
    author_id = models.CharField(
        max_length=USER_ID_MAX_LENGTH, help_text="str(user.pk) of the author.",
    )
    title = models.CharField(
        max_length=TITLE_MAX_LENGTH, blank=True, default="",
        help_text="Optional headline; the kind's title policy decides.",
    )
    body = models.TextField(
        max_length=BODY_COLUMN_MAX_LENGTH, blank=True, default="",
        help_text="Plain text; line breaks kept, no markup.",
    )
    images = models.JSONField(
        default=list, blank=True,
        help_text="Ordered opaque CDN refs (<kind>/<hash>); may be empty.",
    )
    cover = models.CharField(
        max_length=IMAGE_REF_MAX_LENGTH, blank=True, default="",
        help_text="The main image: one of images, or '' for none chosen.",
    )
    status = models.CharField(
        max_length=16, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED,
        help_text="blocked by moderation, deleted (soft) by the author or a moderator.",
    )
    state = models.CharField(
        max_length=STATE_MAX_LENGTH, blank=True, default="",
        help_text="Lifecycle state; '' when the kind has no lifecycle.",
    )
    state_changed_at = models.DateTimeField(
        null=True, blank=True, help_text="When state last moved; null without a lifecycle.",
    )
    due_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Lifecycle due time (created_at + due_hours); overdue when past and not terminal.",
    )
    created_at = models.DateTimeField(auto_now_add=True, help_text="When it was posted.")
    edited_at = models.DateTimeField(
        null=True, blank=True, help_text="Last edit of the content; null when never edited.",
    )
    updated_at = models.DateTimeField(auto_now=True, help_text="Last write of any kind.")

    class Meta:
        app_label = "posts"
        indexes = [
            models.Index(fields=["scope_key", "kind", "status", "-id"], name="posts_scope_kind_idx"),
            models.Index(fields=["scope_key", "kind", "state", "-id"], name="posts_scope_state_idx"),
            models.Index(fields=["author_id", "status", "-id"], name="posts_author_idx"),
        ]

    def __str__(self) -> str:
        return f"Post({self.pk}, {self.kind})"


@access.standard
class PostStateChange(models.Model):
    """One lifecycle move. Append-only: history is never edited or erased
    (an erased actor's id is blanked, the move stays)."""

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="state_changes",
        help_text="The post that moved.",
    )
    from_state = models.CharField(
        max_length=STATE_MAX_LENGTH, blank=True, default="",
        help_text="State before the move; '' for the initial entry.",
    )
    to_state = models.CharField(max_length=STATE_MAX_LENGTH, help_text="State after the move.")
    actor_id = models.CharField(
        max_length=USER_ID_MAX_LENGTH, blank=True, default="",
        help_text="str(user.pk) of who moved it; '' when erased or system.",
    )
    note = models.TextField(
        max_length=NOTE_MAX_LENGTH, blank=True, default="",
        help_text="Optional reason shown with the move.",
    )
    created_at = models.DateTimeField(auto_now_add=True, help_text="When it moved.")

    class Meta:
        app_label = "posts"
        indexes = [models.Index(fields=["post", "id"], name="posts_change_post_idx")]

    def __str__(self) -> str:
        return f"PostStateChange({self.post_id}: {self.from_state}->{self.to_state})"
