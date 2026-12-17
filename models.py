"""Models of stapel-posts.

Users are referenced by ``author_id`` / ``actor_id`` (``str(user.pk)``),
never a foreign key into another module. Images are opaque CDN refs
(``<kind>/<hash>``). The scope is an opaque ``scope_key`` the host's
``SCOPE_PROVIDER`` owns — no foreign key to a workspace.
"""
from __future__ import annotations

from django.db import models
from stapel_core.access import access
from stapel_core.django.cdn import CdnClaim, CdnRefField, CdnRefListField

USER_ID_MAX_LENGTH = 64
SCOPE_KEY_MAX_LENGTH = 255
KIND_MAX_LENGTH = 32
STATE_MAX_LENGTH = 32
TITLE_MAX_LENGTH = 200
BODY_COLUMN_MAX_LENGTH = 20000
IMAGE_REF_MAX_LENGTH = 255
NOTE_MAX_LENGTH = 1000
STATUS_MAX_LENGTH = 32
CATEGORY_MAX_LENGTH = 64
AUDIENCE_KEY_MAX_LENGTH = 64
CLIENT_KEY_MAX_LENGTH = 64
REACH_MAX_LENGTH = 16


class ContentStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_MODERATION = "pending_moderation", "Pending moderation"
    PUBLISHED = "published", "Published"
    UNPUBLISHED = "unpublished", "Unpublished"
    BLOCKED = "blocked", "Blocked"
    DELETED = "deleted", "Deleted"


class HistoryAxis(models.TextChoices):
    STATE = "state", "Lifecycle state"
    STATUS = "status", "Publication status"
    REACH = "reach", "Reach"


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
    images = CdnRefListField(
        blank=True,
        help_text="Ordered opaque CDN refs (<kind>/<hash>); may be empty.",
    )
    cover = CdnRefField(
        max_length=IMAGE_REF_MAX_LENGTH, blank=True, default="",
        help_text="The main image: one of images, or '' for none chosen.",
    )
    status = models.CharField(
        max_length=STATUS_MAX_LENGTH, choices=ContentStatus.choices, default=ContentStatus.PUBLISHED,
        help_text="Publication status; moves only through services.publication "
                  "(blocked by moderation, deleted soft).",
    )
    published_at = models.DateTimeField(
        null=True, blank=True,
        help_text="First publication; kept through unpublish/republish; null while never published.",
    )
    category = models.CharField(
        max_length=CATEGORY_MAX_LENGTH, blank=True, default="",
        help_text="A key of the kind's category vocabulary, or '' for none.",
    )
    audience = models.JSONField(
        default=list, blank=True,
        help_text="Opaque host audience keys; empty = the whole scope. Indexed in PostAudience.",
    )
    expires_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Relevant until; hidden from the default list after it, kept in the archive.",
    )
    important = models.BooleanField(
        default=False, help_text="Announced to the audience on first publication.",
    )
    client_key = models.CharField(
        max_length=CLIENT_KEY_MAX_LENGTH, blank=True, default="",
        help_text="Caller's idempotency key, unique per (author, kind) when set.",
    )
    scope_seq = models.PositiveBigIntegerField(
        null=True, blank=True,
        help_text="Number within (scope, kind), from PostCounter; never reused, gaps allowed.",
    )
    assignee_id = models.CharField(
        max_length=USER_ID_MAX_LENGTH, blank=True, default="",
        help_text="str(user.pk) of who handles it; '' for nobody. History in PostAssignment.",
    )
    state = models.CharField(
        max_length=STATE_MAX_LENGTH, blank=True, default="",
        help_text="Lifecycle state; '' when the kind has no lifecycle.",
    )
    reach = models.CharField(
        max_length=REACH_MAX_LENGTH, blank=True, default="", db_default="",
        help_text="Who reads it, for a kind with read 'post': 'scope' or 'author'; anything else "
                  "(unstamped '') reads as 'author'. Moves only through services.posts.set_reach.",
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

    # The claim key `posts/post/<id>` is frozen: hosts that patched the defect
    # with their own signal already hold claims under it (tests pin it).
    # blocked / draft / unpublished posts keep their media; only a delete releases.
    cdn_claim = CdnClaim(
        service="posts", entity_type="post",
        live=lambda post: post.status != ContentStatus.DELETED,
        watch=("status",),
        proof="tests/test_cdn_claims.py::test_news_post_media_survives_sweep",
    )

    class Meta:
        app_label = "posts"
        indexes = [
            models.Index(fields=["scope_key", "kind", "status", "-id"], name="posts_scope_kind_idx"),
            models.Index(fields=["scope_key", "kind", "state", "-id"], name="posts_scope_state_idx"),
            models.Index(fields=["author_id", "status", "-id"], name="posts_author_idx"),
            models.Index(fields=["scope_key", "kind", "assignee_id"], name="posts_assignee_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["author_id", "kind", "client_key"], condition=~models.Q(client_key=""),
                name="posts_client_key_uniq",
            ),
            models.UniqueConstraint(
                fields=["scope_key", "kind", "scope_seq"], condition=models.Q(scope_seq__isnull=False),
                name="posts_scope_seq_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"Post({self.pk}, {self.kind})"


@access.standard
class PostStateChange(models.Model):
    """One lifecycle move (``axis="state"``), publication move
    (``axis="status"``) or reach change (``axis="reach"``). Append-only: history is never edited or erased (an
    erased actor's id is blanked, the move stays)."""

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="state_changes",
        help_text="The post that moved.",
    )
    axis = models.CharField(
        max_length=8, choices=HistoryAxis.choices, default=HistoryAxis.STATE,
        help_text="state: lifecycle move; status: publication move; reach: who reads the post.",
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


@access.standard
class PostAssignment(models.Model):
    """One (re)assignment of a post. Append-only, like the state history."""

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="assignments",
        help_text="The post assigned.",
    )
    assignee_id = models.CharField(
        max_length=USER_ID_MAX_LENGTH, blank=True, default="",
        help_text="New assignee; '' when unassigned or erased.",
    )
    previous_assignee_id = models.CharField(
        max_length=USER_ID_MAX_LENGTH, blank=True, default="",
        help_text="Assignee before this row; '' for none or erased.",
    )
    actor_id = models.CharField(
        max_length=USER_ID_MAX_LENGTH, blank=True, default="",
        help_text="Who assigned; '' when erased.",
    )
    note = models.TextField(
        max_length=NOTE_MAX_LENGTH, blank=True, default="",
        help_text="Optional reason.",
    )
    created_at = models.DateTimeField(auto_now_add=True, help_text="When it was assigned.")

    class Meta:
        app_label = "posts"
        indexes = [models.Index(fields=["post", "id"], name="posts_assign_post_idx")]

    def __str__(self) -> str:
        return f"PostAssignment({self.post_id}: {self.previous_assignee_id}->{self.assignee_id})"


@access.standard
class PostAudience(models.Model):
    """SQL index of ``Post.audience``: one row per key, rewritten with it."""

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="audience_keys",
        help_text="The addressed post.",
    )
    key = models.CharField(max_length=AUDIENCE_KEY_MAX_LENGTH, help_text="One audience key.")

    class Meta:
        app_label = "posts"
        constraints = [models.UniqueConstraint(fields=["post", "key"], name="posts_audience_uniq")]
        indexes = [models.Index(fields=["key", "post"], name="posts_audience_key_idx")]

    def __str__(self) -> str:
        return f"PostAudience({self.post_id}, {self.key})"


@access.standard
class PostCounter(models.Model):
    """The last ``scope_seq`` handed out per (scope, kind). Incremented in
    place under the row lock of the creating transaction."""

    scope_key = models.CharField(
        max_length=SCOPE_KEY_MAX_LENGTH, blank=True, default="", help_text="The scope.",
    )
    kind = models.CharField(max_length=KIND_MAX_LENGTH, help_text="The kind.")
    value = models.PositiveBigIntegerField(default=0, help_text="Last number handed out.")

    class Meta:
        app_label = "posts"
        constraints = [models.UniqueConstraint(fields=["scope_key", "kind"], name="posts_counter_uniq")]

    def __str__(self) -> str:
        return f"PostCounter({self.scope_key!r}, {self.kind}={self.value})"
