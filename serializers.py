"""Serializers for the stapel-posts API.

The class names are the codegen contract: drf-spectacular names each
component after its serializer minus the ``Serializer`` suffix
(``PostResponse``, ``PostPage``, …), and a frontend pair generates its
client from those names. Every CharField declares a ``max_length``.
"""
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from stapel_core.media.drf import VariantMetaSerializer

from . import models as m
from .kinds import EXTRA_POLICIES, NOTE_POLICIES, REACHES, READ_POLICIES, TITLE_POLICIES
from .services.posts import ATTENTION_BUCKETS
from .services.publication import STATUS_REASONS

IMAGE_META_STATUSES = ("ok", "partial", "missing")


@extend_schema_field({"type": "integer", "format": "int64"})
class ByteSizeField(serializers.IntegerField):
    """A file size: 64 bits, for clients that generate a type from the schema."""


class ImageObjectSerializer(serializers.Serializer):
    """The fleet's one image object (stapel-cdn's describe vocabulary)."""

    ref = serializers.CharField(max_length=m.IMAGE_REF_MAX_LENGTH)
    mime = serializers.CharField(max_length=100, allow_null=True)
    ext = serializers.CharField(max_length=16, allow_null=True)
    bytes = ByteSizeField(allow_null=True)
    width = serializers.IntegerField(allow_null=True)
    height = serializers.IntegerField(allow_null=True)
    aspect = serializers.FloatField(allow_null=True)
    square = serializers.BooleanField(allow_null=True)
    animated = serializers.BooleanField(allow_null=True)
    preview_b64 = serializers.CharField(max_length=16384, allow_null=True)
    preview_kind = serializers.CharField(max_length=32, allow_null=True)
    variants = VariantMetaSerializer(many=True)
    url = serializers.CharField(max_length=2048, allow_null=True)
    meta_status = serializers.ChoiceField(choices=IMAGE_META_STATUSES)
    meta_reason = serializers.CharField(max_length=64, allow_null=True)


class AuthorCardSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH)
    display_name = serializers.CharField(max_length=255, allow_blank=True)
    avatar = ImageObjectSerializer(allow_null=True)


class StateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=m.STATE_MAX_LENGTH)
    label = serializers.CharField(max_length=255, allow_blank=True)
    terminal = serializers.BooleanField()
    stops_due = serializers.BooleanField(
        help_text="Waiting on someone the due time does not measure: never overdue (finished states too).")
    finished = serializers.BooleanField(
        help_text="The work is over: a terminal state, or a finished one that may still be left (a reopen). "
                  "List filter finished=true|false.")


class TransitionSerializer(StateSerializer):
    """A lifecycle move the caller may take now: the target state and its note policy."""

    note = serializers.ChoiceField(
        choices=NOTE_POLICIES,
        help_text="required: POST transition/ without a note answers 400 posts_note_required; "
                  "optional: a note may be sent.")


class CategorySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=m.CATEGORY_MAX_LENGTH)
    label = serializers.CharField(max_length=255, allow_blank=True)


def _audience_field(**extra):
    return serializers.ListField(
        child=serializers.CharField(max_length=m.AUDIENCE_KEY_MAX_LENGTH), max_length=50, **extra,
    )


class PostResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.CharField(max_length=m.KIND_MAX_LENGTH)
    scope_key = serializers.CharField(max_length=m.SCOPE_KEY_MAX_LENGTH, allow_blank=True)
    author_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH)
    author = AuthorCardSerializer(allow_null=True)
    title = serializers.CharField(max_length=m.TITLE_MAX_LENGTH, allow_blank=True)
    body = serializers.CharField(max_length=m.BODY_COLUMN_MAX_LENGTH, allow_blank=True)
    images = ImageObjectSerializer(many=True)
    cover = ImageObjectSerializer(allow_null=True)
    status = serializers.ChoiceField(choices=m.ContentStatus.choices)
    state = StateSerializer(allow_null=True)
    state_changed_at = serializers.DateTimeField(allow_null=True)
    due_at = serializers.DateTimeField(allow_null=True)
    overdue = serializers.BooleanField()
    created_at = serializers.DateTimeField()
    edited_at = serializers.DateTimeField(allow_null=True)
    editable = serializers.BooleanField()
    deletable = serializers.BooleanField()
    discussable = serializers.BooleanField()
    transitions = TransitionSerializer(
        many=True,
        help_text="Lifecycle moves THIS caller may take now (only on a published post); exactly what "
                  "POST transition/ accepts from them.")
    statuses = serializers.ListField(
        child=serializers.ChoiceField(choices=m.ContentStatus.choices),
        help_text="Publication statuses THIS caller may move the post to; exactly what POST publication/ "
                  "accepts from them. A publication note is always optional.")
    category = CategorySerializer(allow_null=True)
    audience = _audience_field()
    published_at = serializers.DateTimeField(allow_null=True)
    expires_at = serializers.DateTimeField(allow_null=True)
    expired = serializers.BooleanField()
    important = serializers.BooleanField()
    scope_seq = serializers.IntegerField(allow_null=True)
    assignee_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    assignee = AuthorCardSerializer(allow_null=True)
    assignable = serializers.BooleanField(
        help_text="THIS caller may POST assign/ and GET assignees/ (lifecycle, published, assign right).")
    updated_at = serializers.DateTimeField()
    attention = serializers.ChoiceField(
        choices=ATTENTION_BUCKETS, allow_null=True,
        help_text="The bucket of ordering=attention: overdue | waiting (for pickup: initial state or "
                  "unassigned) | open | paused (a stops_due state) | closed (terminal). Null without a "
                  "lifecycle.")
    status_reason = serializers.ChoiceField(
        choices=STATUS_REASONS, allow_null=True,
        help_text="Why the post is in its current status, for its author and publishers only (null for "
                  "everyone else and for an unexplained status): declined (a submission refused by a "
                  "publisher), returned (sent back to draft by a publisher), taken_down (a live post "
                  "unpublished by a publisher), withdrawn (by its author), blocked (moderation).")
    status_note = serializers.CharField(
        max_length=m.NOTE_MAX_LENGTH, allow_blank=True,
        help_text="The note of the move status_reason names; blank when status_reason is null.")
    extra = serializers.DictField(
        allow_null=True,
        help_text="Read-only data the host attaches per kind (the kind's extra_reader); null when none.")
    reach = serializers.ChoiceField(
        choices=REACHES,
        help_text="Who reads it: scope (every reader of the scope the audience admits) or author (the author "
                  "and the processing side). The kind's read policy, or the post's own for a read 'post' kind.")
    reach_editable = serializers.BooleanField(
        help_text="THIS caller may POST reach/ now (a read 'post' kind and its reach_change rule).")


class PostCreateResponseSerializer(PostResponseSerializer):
    """The created post; a replayed ``client_key`` answers 200 with the first one."""

    replayed = serializers.BooleanField(
        help_text="True when client_key matched an earlier create: nothing was created (HTTP 200).")


class PostPageSerializer(serializers.Serializer):
    """The AnchorPagination envelope of the post list (schema only)."""

    items = PostResponseSerializer(many=True)
    next_anchor = serializers.IntegerField(allow_null=True)
    prev_anchor = serializers.IntegerField(allow_null=True)
    has_next = serializers.BooleanField()
    has_prev = serializers.BooleanField()
    count = serializers.IntegerField()


def _images_field(**extra):
    return serializers.ListField(
        child=serializers.CharField(max_length=m.IMAGE_REF_MAX_LENGTH),
        max_length=100, **extra,
    )


class PostCreateRequestSerializer(serializers.Serializer):
    kind = serializers.CharField(max_length=m.KIND_MAX_LENGTH)
    title = serializers.CharField(max_length=m.TITLE_MAX_LENGTH, required=False, allow_blank=True, default="")
    body = serializers.CharField(max_length=m.BODY_COLUMN_MAX_LENGTH, required=False, allow_blank=True,
                                 default="", trim_whitespace=False)
    images = _images_field(required=False, default=list)
    cover = serializers.CharField(max_length=m.IMAGE_REF_MAX_LENGTH, required=False, allow_blank=True,
                                  default="")
    category = serializers.CharField(max_length=m.CATEGORY_MAX_LENGTH, required=False, allow_blank=True,
                                     default="")
    audience = _audience_field(required=False, default=list)
    expires_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    important = serializers.BooleanField(required=False, default=False)
    client_key = serializers.CharField(max_length=m.CLIENT_KEY_MAX_LENGTH, required=False, allow_blank=True,
                                       default="")
    status = serializers.ChoiceField(choices=m.ContentStatus.choices, required=False,
                                     default=m.ContentStatus.PUBLISHED)
    extra = serializers.DictField(
        required=False, allow_null=True, default=None,
        help_text="Opaque data for the kind's create hook (kind policy extra: none | optional | "
                  "required); never stored by posts. Bounded by EXTRA_MAX_BYTES.")
    reach = serializers.CharField(
        max_length=m.REACH_MAX_LENGTH, required=False, allow_blank=True, default="",
        help_text="Who reads it, for a kind with read 'post' only: scope | author; blank = the kind's "
                  "reach_default. Another value is 400 posts_reach_invalid; any value for another kind is "
                  "400 posts_reach_not_allowed.")


class PostUpdateRequestSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=m.TITLE_MAX_LENGTH, required=False, allow_blank=True)
    body = serializers.CharField(max_length=m.BODY_COLUMN_MAX_LENGTH, required=False, allow_blank=True,
                                 trim_whitespace=False)
    images = _images_field(required=False)
    cover = serializers.CharField(max_length=m.IMAGE_REF_MAX_LENGTH, required=False, allow_blank=True)
    category = serializers.CharField(max_length=m.CATEGORY_MAX_LENGTH, required=False, allow_blank=True)
    audience = _audience_field(required=False)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    important = serializers.BooleanField(required=False)


class TransitionRequestSerializer(serializers.Serializer):
    to_state = serializers.CharField(max_length=m.STATE_MAX_LENGTH)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, required=False, allow_blank=True, default="")
    from_state = serializers.CharField(max_length=m.STATE_MAX_LENGTH, required=False, allow_blank=True,
                                       default="")


class ReachRequestSerializer(serializers.Serializer):
    reach = serializers.CharField(
        max_length=m.REACH_MAX_LENGTH,
        help_text="scope | author (another value is 400 posts_reach_invalid). The current value is a no-op.")


class PublicationRequestSerializer(serializers.Serializer):
    to_status = serializers.ChoiceField(choices=m.ContentStatus.choices)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, required=False, allow_blank=True, default="")


class AssignRequestSerializer(serializers.Serializer):
    assignee_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, required=False, allow_blank=True, default="")


class AssignmentResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    assignee_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    assignee = AuthorCardSerializer(allow_null=True)
    previous_assignee_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    actor_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    actor = AuthorCardSerializer(allow_null=True)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, allow_blank=True)
    created_at = serializers.DateTimeField()


class AssigneeCandidatesResponseSerializer(serializers.Serializer):
    """Users the caller may assign the post to (``assignee_capability`` holders of its scope)."""

    items = AuthorCardSerializer(many=True)
    has_more = serializers.BooleanField()


class LifecycleSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=64)
    initial = serializers.CharField(max_length=m.STATE_MAX_LENGTH)
    states = StateSerializer(many=True)


class KindResponseSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=m.KIND_MAX_LENGTH)
    title = serializers.ChoiceField(choices=TITLE_POLICIES)
    categories = CategorySerializer(many=True)
    category_required = serializers.BooleanField()
    drafts = serializers.BooleanField()
    premoderation = serializers.BooleanField()
    audience = serializers.BooleanField()
    discussion = serializers.BooleanField()
    extra = serializers.ChoiceField(
        choices=EXTRA_POLICIES,
        help_text="Whether create takes the opaque extra object: none (refused) | optional | required.")
    read = serializers.ChoiceField(
        choices=READ_POLICIES,
        help_text="Who reads its posts: scope | author (the author and the processing side) | post (each "
                  "post's own reach, sent on create).")
    reach_default = serializers.ChoiceField(
        choices=REACHES,
        help_text="The reach a post gets when create sends none (for scope and author kinds: that policy).")
    author_changes_reach = serializers.BooleanField(
        help_text="A read 'post' kind whose authors may change a post's reach after creation (POST reach/).")
    lifecycle = LifecycleSerializer(allow_null=True)
    can_write = serializers.BooleanField()
    can_publish = serializers.BooleanField()
    can_assign = serializers.BooleanField()


class AudiencePreviewResponseSerializer(serializers.Serializer):
    keys = _audience_field()
    unknown_keys = serializers.ListField(child=serializers.CharField(max_length=m.AUDIENCE_KEY_MAX_LENGTH))
    recipients = serializers.IntegerField()


class StateChangeResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    from_state = StateSerializer(allow_null=True)
    to_state = StateSerializer()
    actor_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    actor = AuthorCardSerializer(allow_null=True)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, allow_blank=True)
    created_at = serializers.DateTimeField()
    axis = serializers.ChoiceField(choices=m.HistoryAxis.choices)


class DiscussionResponseSerializer(serializers.Serializer):
    conversation_id = serializers.CharField(max_length=64)
    created = serializers.BooleanField()
