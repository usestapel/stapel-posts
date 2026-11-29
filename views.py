"""DRF views for stapel-posts — thin over ``services``.

Reads need an authenticated caller the scope provider admits to the scope;
writes admit a guest session statically and enforce
``WRITE_REQUIRES_ACCOUNT`` in the body.
"""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import permissions
from stapel_core.django.api.errors import StapelErrorResponse
from stapel_core.django.api.pagination import AnchorPagination
from stapel_core.django.api.permissions import ANONYMOUS_ALLOWED
from stapel_core.django.api.views import StapelAPIView
from stapel_core.flows import flow_step

from .flows import PUBLISH, TRACK
from .presenters import get_post_presenter, get_state_change_presenter
from .serializers import (
    DiscussionResponseSerializer,
    PostCreateRequestSerializer,
    PostPageSerializer,
    PostResponseSerializer,
    PostUpdateRequestSerializer,
    StateChangeResponseSerializer,
    TransitionRequestSerializer,
)
from .services import PostsError
from .services import discussion as discussion_service
from .services import posts as post_service

TAGS = ["Posts"]
_TRUTHY = {"true", "1", "yes", "on"}
_FALSY = {"false", "0", "no", "off"}


class PostAnchorPagination(AnchorPagination):
    """The post list, newest first, anchored on the id."""

    page_size = 20
    max_page_size = 100
    anchor_field = "id"
    anchor_type = "integer"
    ordering = "-id"


_LIST_PARAMETERS = [
    OpenApiParameter("kind", str, OpenApiParameter.QUERY, required=False,
                     description="Comma list of kinds; default every kind the caller may read."),
    OpenApiParameter("state", str, OpenApiParameter.QUERY, required=False,
                     description="Only posts in this lifecycle state."),
    OpenApiParameter("mine", bool, OpenApiParameter.QUERY, required=False,
                     description="Only the caller's own posts."),
    OpenApiParameter("overdue", bool, OpenApiParameter.QUERY, required=False,
                     description="true: past due and not terminal; false: the rest."),
    OpenApiParameter("anchor", int, OpenApiParameter.QUERY, required=False,
                     description="Id to continue after (exclusive)."),
    OpenApiParameter("limit", int, OpenApiParameter.QUERY, required=False,
                     description=f"Page size, default {PostAnchorPagination.page_size}, "
                                 f"max {PostAnchorPagination.max_page_size}."),
    OpenApiParameter("direction", str, OpenApiParameter.QUERY, required=False,
                     enum=["next", "prev", "center"], description="Walk direction from the anchor."),
]


def _flag(request, name):
    value = str(request.query_params.get(name, "")).strip().lower()
    if value in _TRUTHY:
        return True
    if value in _FALSY:
        return False
    return None


class _PostsView(StapelAPIView):
    """Renders a service refusal as the fleet error envelope."""

    permission_classes = [permissions.IsAuthenticated]
    stapel_anonymous_access = ANONYMOUS_ALLOWED

    def handle_exception(self, exc):
        if isinstance(exc, PostsError):
            return StapelErrorResponse(exc.status, exc.key, exc.params)
        return super().handle_exception(exc)

    def _post_response(self, request, post, *, status=200):
        dto = get_post_presenter()().present(post, request)
        return self.serialized_response(dto, status=status)


@extend_schema(tags=TAGS)
class PostsView(_PostsView):
    """The posts of the caller's scope; publish one."""

    request_serializer_class = PostCreateRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_list", parameters=_LIST_PARAMETERS,
                   responses={200: PostPageSerializer})
    @flow_step(PUBLISH, order=2, note="Read the posts of the space")
    def get(self, request):
        raw_kinds = str(request.query_params.get("kind", "")).strip()
        qs = post_service.listing(
            request,
            kinds=[k for k in raw_kinds.split(",") if k] or None,
            state=str(request.query_params.get("state", "")).strip(),
            mine=bool(_flag(request, "mine")),
            overdue=_flag(request, "overdue"),
        )
        paginator = PostAnchorPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        dtos = get_post_presenter()().present_many(page, request)
        return paginator.get_paginated_response(PostResponseSerializer(dtos, many=True).data)

    @extend_schema(operation_id="posts_create", request=PostCreateRequestSerializer,
                   responses={201: PostResponseSerializer})
    @flow_step(PUBLISH, order=3, note="Publish a post of a kind the caller may write")
    def post(self, request):
        data = self.validated_request_data(request)
        post = post_service.create_post(
            request, kind=data["kind"], title=data.get("title") or "", body=data.get("body") or "",
            images=data.get("images") or [], cover=data.get("cover") or "",
        )
        return self._post_response(request, post, status=201)


@extend_schema(tags=TAGS)
class PostDetailView(_PostsView):
    """One post; its author (or a moderator) edits or deletes it."""

    request_serializer_class = PostUpdateRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_retrieve", responses={200: PostResponseSerializer})
    @flow_step(PUBLISH, order=4, note="Open one post")
    def get(self, request, post_id):
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)

    @extend_schema(operation_id="posts_partial_update", request=PostUpdateRequestSerializer,
                   responses={200: PostResponseSerializer})
    @flow_step(PUBLISH, order=5, note="Edit the post")
    def patch(self, request, post_id):
        data = self.validated_request_data(request, partial=True)
        post = post_service.update_post(
            request, post_id, title=data.get("title"), body=data.get("body"),
            images=data.get("images"), cover=data.get("cover"),
        )
        return self._post_response(request, post)

    @extend_schema(operation_id="posts_destroy", responses={204: None})
    @flow_step(PUBLISH, order=6, note="Delete the post")
    def delete(self, request, post_id):
        post_service.delete_post(request, post_id)
        return self.serialized_response(None, status=204)


@extend_schema(tags=TAGS)
class PostTransitionView(_PostsView):
    """Move a post along its kind's lifecycle."""

    request_serializer_class = TransitionRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_transition_create", request=TransitionRequestSerializer,
                   responses={200: PostResponseSerializer})
    @flow_step(TRACK, order=2, note="A processor moves the post to its next status")
    def post(self, request, post_id):
        data = self.validated_request_data(request)
        post_service.transition(request, post_id, to_state=data["to_state"], note=data.get("note") or "")
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)


@extend_schema(tags=TAGS)
class PostHistoryView(_PostsView):
    """Every lifecycle move of a post, oldest first."""

    response_serializer_class = StateChangeResponseSerializer

    @extend_schema(operation_id="posts_history_list",
                   responses={200: StateChangeResponseSerializer(many=True)})
    @flow_step(TRACK, order=3, note="Read the status history")
    def get(self, request, post_id):
        changes = post_service.history(request, post_id)
        _, kind = post_service.get_visible(request, post_id)
        dtos = get_state_change_presenter()().present_many(changes, kind.lifecycle)
        return self.serialized_response(dtos, many=True)


@extend_schema(tags=TAGS)
class PostDiscussionView(_PostsView):
    """Get-or-open the chat room about a post."""

    response_serializer_class = DiscussionResponseSerializer

    @extend_schema(operation_id="posts_discussion_create", request=None,
                   responses={200: DiscussionResponseSerializer})
    @flow_step(PUBLISH, order=7, note="Open the post's discussion room")
    def post(self, request, post_id):
        return self.serialized_response(discussion_service.open_discussion(request, post_id))
