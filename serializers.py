"""Serializers for the stapel-posts API.

The class names are the codegen contract: drf-spectacular names each
component after its serializer minus the ``Serializer`` suffix
(``PostResponse``, ``PostPage``, …), and a frontend pair generates its
client from those names. Every CharField declares a ``max_length``.
"""
from rest_framework import serializers
from stapel_core.media.drf import VariantMetaSerializer

from . import models as m

IMAGE_META_STATUSES = ("ok", "partial", "missing")


class ImageObjectSerializer(serializers.Serializer):
    """The fleet's one image object (stapel-cdn's describe vocabulary)."""

    ref = serializers.CharField(max_length=m.IMAGE_REF_MAX_LENGTH)
    mime = serializers.CharField(max_length=100, allow_null=True)
    ext = serializers.CharField(max_length=16, allow_null=True)
    bytes = serializers.IntegerField(allow_null=True)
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
    transitions = StateSerializer(many=True)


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


class PostUpdateRequestSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=m.TITLE_MAX_LENGTH, required=False, allow_blank=True)
    body = serializers.CharField(max_length=m.BODY_COLUMN_MAX_LENGTH, required=False, allow_blank=True,
                                 trim_whitespace=False)
    images = _images_field(required=False)
    cover = serializers.CharField(max_length=m.IMAGE_REF_MAX_LENGTH, required=False, allow_blank=True)


class TransitionRequestSerializer(serializers.Serializer):
    to_state = serializers.CharField(max_length=m.STATE_MAX_LENGTH)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, required=False, allow_blank=True, default="")


class StateChangeResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    from_state = StateSerializer(allow_null=True)
    to_state = StateSerializer()
    actor_id = serializers.CharField(max_length=m.USER_ID_MAX_LENGTH, allow_blank=True)
    actor = AuthorCardSerializer(allow_null=True)
    note = serializers.CharField(max_length=m.NOTE_MAX_LENGTH, allow_blank=True)
    created_at = serializers.DateTimeField()


class DiscussionResponseSerializer(serializers.Serializer):
    conversation_id = serializers.CharField(max_length=64)
    created = serializers.BooleanField()
