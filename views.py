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

from .errors import ERR_400_AUDIENCE_NOT_ALLOWED
from .flows import PUBLISH, TRACK
from .presenters import (
    get_assignment_presenter,
    get_kind_presenter,
    get_post_presenter,
    get_state_change_presenter,
)
from .serializers import (
    AssigneeCandidatesResponseSerializer,
    AssignmentResponseSerializer,
    AssignRequestSerializer,
    AudiencePreviewResponseSerializer,
    DiscussionResponseSerializer,
    KindResponseSerializer,
    PostCreateRequestSerializer,
    PostCreateResponseSerializer,
    PostPageSerializer,
    PostResponseSerializer,
    PostUpdateRequestSerializer,
    PublicationRequestSerializer,
    ReachRequestSerializer,
    StateChangeResponseSerializer,
    TransitionRequestSerializer,
)
from .services import PostsError
from .services import assignment as assignment_service
from .services import audience as audience_service
from .services import discussion as discussion_service
from .services import posts as post_service
from .services import publication as publication_service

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


class PostPositionPagination(PostAnchorPagination):
    """Pages of a computed ordering: the anchor is a position — the count of
    rows up to and including the anchor row — not a field value."""

    def paginate_queryset(self, queryset, request, view=None):
        self.request = request
        self.limit = self._get_limit(request)
        try:
            anchor = max(int(request.query_params.get(self.anchor_param) or 0), 0)
        except (TypeError, ValueError):
            anchor = 0
        backward = request.query_params.get(self.direction_param) == "prev" and anchor > 0
        start = max(anchor - 1 - self.limit, 0) if backward else anchor
        stop = anchor - 1 if backward else start + self.limit
        rows = list(queryset[start:stop + (0 if backward else 1)])
        self._has_next = backward or len(rows) > self.limit
        self._items = rows[:self.limit]
        self._has_prev = start > 0
        for offset, row in enumerate(self._items, start=start + 1):
            row.list_position = offset
        self._order_field = "list_position"
        return self._items


def _csv(request, name) -> list[str]:
    raw = str(request.query_params.get(name, "")).strip()
    return [part.strip() for part in raw.split(",") if part.strip()]


_LIST_PARAMETERS = [
    OpenApiParameter("kind", str, OpenApiParameter.QUERY, required=False,
                     description="Comma list of kinds; default every kind the caller may read."),
    OpenApiParameter("state", str, OpenApiParameter.QUERY, required=False,
                     description="Only posts in this lifecycle state."),
    OpenApiParameter("state__in", str, OpenApiParameter.QUERY, required=False,
                     description="Comma list of lifecycle states."),
    OpenApiParameter("status", str, OpenApiParameter.QUERY, required=False,
                     description="Comma list of publication statuses; default published. Drafts, "
                                 "pending and unpublished rows only reach their author and the kind's "
                                 "publishers; blocked ones their author and moderators."),
    OpenApiParameter("category", str, OpenApiParameter.QUERY, required=False,
                     description="Comma list of category keys."),
    OpenApiParameter("terminal", bool, OpenApiParameter.QUERY, required=False,
                     description="true: closed (terminal state); false: open."),
    OpenApiParameter("finished", bool, OpenApiParameter.QUERY, required=False,
                     description="true: the work is over (a finished or terminal state, reopenable or "
                                 "not); false: the rest."),
    OpenApiParameter("expired", str, OpenApiParameter.QUERY, required=False,
                     enum=list(post_service.EXPIRED_FILTERS),
                     description="false (default): hide posts past expires_at; true: only those "
                                 "(the archive); any: both."),
    OpenApiParameter("assignee", str, OpenApiParameter.QUERY, required=False,
                     description="A user id, 'me' or 'none'."),
    OpenApiParameter("q", str, OpenApiParameter.QUERY, required=False,
                     description="Search in title and text; a number (optionally #-prefixed) also "
                                 "matches scope_seq."),
    OpenApiParameter("ordering", str, OpenApiParameter.QUERY, required=False,
                     enum=list(post_service.ORDERINGS),
                     description="newest (default, id anchors) | published | updated | important | "
                                 "attention: overdue, then waiting for pickup (initial state or "
                                 "unassigned), then other open, then paused (stops_due states), then "
                                 "closed; open rows by due time, closed by most recently closed. "
                                 "Orderings other than newest page by position: the anchor is a "
                                 "row count."),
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

    def _post_response(self, request, post, *, status=200, replayed=None):
        # A swapped presenter keeps the 0.2.0 signature ``present(post, request)``.
        dto = get_post_presenter()().present(post, request)
        if replayed is not None:
            dto.replayed = bool(replayed)
        return self.serialized_response(dto, status=status)


@extend_schema(tags=TAGS)
class PostsView(_PostsView):
    """The posts of the caller's scope; publish one."""

    request_serializer_class = PostCreateRequestSerializer
    response_serializer_class = PostCreateResponseSerializer

    @extend_schema(operation_id="posts_list", parameters=_LIST_PARAMETERS,
                   responses={200: PostPageSerializer})
    @flow_step(PUBLISH, order=2, note="Read the posts of the space")
    def get(self, request):
        ordering = str(request.query_params.get("ordering", "") or "newest").strip()
        if ordering not in post_service.ORDERINGS:
            ordering = "newest"
        expired = str(request.query_params.get("expired", "") or "false").strip().lower()
        qs = post_service.listing(
            request,
            kinds=_csv(request, "kind") or None,
            state=str(request.query_params.get("state", "")).strip(),
            states=_csv(request, "state__in"),
            mine=bool(_flag(request, "mine")),
            overdue=_flag(request, "overdue"),
            statuses=_csv(request, "status") or None,
            categories=_csv(request, "category"),
            terminal=_flag(request, "terminal"),
            finished=_flag(request, "finished"),
            expired=expired if expired in post_service.EXPIRED_FILTERS else "false",
            assignee=str(request.query_params.get("assignee", "")).strip(),
            q=str(request.query_params.get("q", "")).strip()[:200],
            ordering=ordering,
        )
        paginator = PostAnchorPagination() if ordering == "newest" else PostPositionPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        dtos = get_post_presenter()().present_many(page, request)
        return paginator.get_paginated_response(PostResponseSerializer(dtos, many=True).data)

    @extend_schema(operation_id="posts_create", request=PostCreateRequestSerializer,
                   responses={201: PostCreateResponseSerializer, 200: PostCreateResponseSerializer})
    @flow_step(PUBLISH, order=5, note="Publish a post, keep a draft or submit it for moderation")
    def post(self, request):
        data = self.validated_request_data(request)
        post, created = post_service.create_post(
            request, kind=data["kind"], title=data.get("title") or "", body=data.get("body") or "",
            images=data.get("images") or [], cover=data.get("cover") or "",
            category=data.get("category") or "", audience_keys=data.get("audience") or [],
            expires_at=data.get("expires_at"), important=bool(data.get("important")),
            client_key=data.get("client_key") or "", status=data.get("status") or "published",
            extra=data.get("extra"), reach=data.get("reach") or None,
        )
        return self._post_response(request, post, status=201 if created else 200, replayed=not created)


@extend_schema(tags=TAGS)
class PostDetailView(_PostsView):
    """One post; its author (or a moderator) edits or deletes it."""

    request_serializer_class = PostUpdateRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_retrieve", responses={200: PostResponseSerializer})
    @flow_step(PUBLISH, order=6, note="Open one post")
    def get(self, request, post_id):
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)

    @extend_schema(operation_id="posts_partial_update", request=PostUpdateRequestSerializer,
                   responses={200: PostResponseSerializer})
    @flow_step(PUBLISH, order=8, note="Edit the post")
    def patch(self, request, post_id):
        data = self.validated_request_data(request, partial=True)
        extra = {"expires_at": data["expires_at"]} if "expires_at" in data else {}
        post = post_service.update_post(
            request, post_id, title=data.get("title"), body=data.get("body"),
            images=data.get("images"), cover=data.get("cover"), category=data.get("category"),
            audience_keys=data.get("audience"), important=data.get("important"), **extra,
        )
        return self._post_response(request, post)

    @extend_schema(operation_id="posts_destroy", responses={204: None})
    @flow_step(PUBLISH, order=9, note="Delete the post")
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
        post_service.transition(request, post_id, to_state=data["to_state"], note=data.get("note") or "",
                                from_state=data.get("from_state") or "")
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)


@extend_schema(tags=TAGS)
class PostReachView(_PostsView):
    """Change who reads a post of a read 'post' kind (scope or author)."""

    request_serializer_class = ReachRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_reach_create", request=ReachRequestSerializer,
                   responses={200: PostResponseSerializer})
    @flow_step(PUBLISH, order=13, note="The author changes who reads the post")
    def post(self, request, post_id):
        data = self.validated_request_data(request)
        post_service.set_reach(request, post_id, reach=data["reach"])
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)


@extend_schema(tags=TAGS)
class PostPublicationView(_PostsView):
    """Move a post's publication status (submit, publish, approve, return, reject, unpublish)."""

    request_serializer_class = PublicationRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_publication_create", request=PublicationRequestSerializer,
                   responses={200: PostResponseSerializer})
    @flow_step(PUBLISH, order=7, note="Submit, approve, publish or unpublish the post")
    def post(self, request, post_id):
        data = self.validated_request_data(request)
        publication_service.move(request, post_id, to_status=data["to_status"], note=data.get("note") or "")
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)


@extend_schema(tags=TAGS)
class PostAssignView(_PostsView):
    """Assign the post to someone who handles it ('' unassigns)."""

    request_serializer_class = AssignRequestSerializer
    response_serializer_class = PostResponseSerializer

    @extend_schema(operation_id="posts_assign_create", request=AssignRequestSerializer,
                   responses={200: PostResponseSerializer})
    @flow_step(TRACK, order=3, note="A processor assigns the request")
    def post(self, request, post_id):
        data = self.validated_request_data(request)
        assignment_service.assign(request, post_id, assignee_id=data.get("assignee_id") or "",
                                  note=data.get("note") or "")
        post, _ = post_service.get_visible(request, post_id)
        return self._post_response(request, post)


@extend_schema(tags=TAGS)
class PostAssignmentsView(_PostsView):
    """Every (re)assignment of a post, oldest first."""

    response_serializer_class = AssignmentResponseSerializer

    @extend_schema(operation_id="posts_assignments_list",
                   responses={200: AssignmentResponseSerializer(many=True)})
    @flow_step(TRACK, order=5, note="Read who handled the request")
    def get(self, request, post_id):
        rows = assignment_service.assignments(request, post_id)
        return self.serialized_response(get_assignment_presenter()().present_many(rows), many=True)


@extend_schema(tags=TAGS)
class PostAssigneesView(_PostsView):
    """Who THIS caller may assign the post to (for an assignee picker)."""

    response_serializer_class = AssigneeCandidatesResponseSerializer

    @extend_schema(
        operation_id="posts_assignees_retrieve",
        parameters=[OpenApiParameter(
            "limit", int, OpenApiParameter.QUERY, required=False,
            description=f"At most this many users, default {assignment_service.CANDIDATES_DEFAULT_LIMIT}, "
                        f"max {assignment_service.CANDIDATES_MAX_LIMIT}; has_more says whether more exist.")],
        responses={200: AssigneeCandidatesResponseSerializer},
    )
    @flow_step(TRACK, order=8, note="List who the request can be assigned to")
    def get(self, request, post_id):
        try:
            limit = int(request.query_params.get("limit") or assignment_service.CANDIDATES_DEFAULT_LIMIT)
        except (TypeError, ValueError):
            limit = assignment_service.CANDIDATES_DEFAULT_LIMIT
        ids, has_more = assignment_service.candidates(request, post_id, limit=limit)
        return self.serialized_response(get_assignment_presenter()().present_candidates(ids, has_more))


@extend_schema(tags=TAGS)
class KindsView(_PostsView):
    """The kinds of the caller's scope and what THIS caller may do with each."""

    response_serializer_class = KindResponseSerializer

    @extend_schema(operation_id="posts_kinds_list", responses={200: KindResponseSerializer(many=True)})
    @flow_step(PUBLISH, order=3, note="Read the kinds, categories and statuses of the space")
    def get(self, request):
        from .kinds import get_kind, kind_names
        from .services.access import can_read_scope, forbidden

        scope_key = post_service._resolve_scope(request)
        if not can_read_scope(request, scope_key):
            raise forbidden()
        kinds = [get_kind(name) for name in kind_names()]
        dtos = get_kind_presenter()().present_many(kinds, request, scope_key)
        return self.serialized_response(dtos, many=True)


@extend_schema(tags=TAGS)
class AudiencePreviewView(_PostsView):
    """How many people an audience reaches, and which keys are unknown."""

    response_serializer_class = AudiencePreviewResponseSerializer

    @extend_schema(
        operation_id="posts_audience_retrieve",
        parameters=[
            OpenApiParameter("kind", str, OpenApiParameter.QUERY, required=True,
                             description="The kind being written (the caller must be able to write it)."),
            OpenApiParameter("keys", str, OpenApiParameter.QUERY, required=False,
                             description="Comma list of audience keys; empty = the whole scope."),
        ],
        responses={200: AudiencePreviewResponseSerializer},
    )
    @flow_step(PUBLISH, order=4, note="Count the recipients of the chosen audience")
    def get(self, request):
        from .services.access import forbidden, may_write

        kind = post_service.kind_or_400(str(request.query_params.get("kind", "")).strip())
        scope_key = post_service._resolve_scope(request)
        if not may_write(request, scope_key, kind):
            raise forbidden()
        if not kind.audience:
            raise PostsError(400, ERR_400_AUDIENCE_NOT_ALLOWED)
        keys = audience_service.clean_keys(_csv(request, "keys"))
        answer = audience_service.recipients(scope_key, keys, count_only=True)
        return self.serialized_response(
            {"keys": keys, "unknown_keys": answer["unknown_keys"], "recipients": answer["count"]},
        )


@extend_schema(tags=TAGS)
class PostHistoryView(_PostsView):
    """Every lifecycle move of a post, oldest first."""

    response_serializer_class = StateChangeResponseSerializer

    @extend_schema(operation_id="posts_history_list",
                   parameters=[OpenApiParameter("axis", str, OpenApiParameter.QUERY, required=False,
                                                enum=["state", "status", "reach"],
                                                description="Only lifecycle (state), publication "
                                                            "(status) or reach changes; default all. "
                                                            "Publication moves reach only the author, "
                                                            "publishers and moderators.")],
                   responses={200: StateChangeResponseSerializer(many=True)})
    @flow_step(TRACK, order=4, note="Read the status history")
    def get(self, request, post_id):
        axis = str(request.query_params.get("axis", "")).strip()
        changes = post_service.history(request, post_id, axis=axis if axis in ("state", "status", "reach") else "")
        _, kind = post_service.get_visible(request, post_id)
        dtos = get_state_change_presenter()().present_many(changes, kind.lifecycle)
        return self.serialized_response(dtos, many=True)


@extend_schema(tags=TAGS)
class PostDiscussionView(_PostsView):
    """Get-or-open the chat room about a post."""

    response_serializer_class = DiscussionResponseSerializer

    @extend_schema(operation_id="posts_discussion_create", request=None,
                   responses={200: DiscussionResponseSerializer})
    @flow_step(PUBLISH, order=10, note="Open the post's discussion room")
    def post(self, request, post_id):
        return self.serialized_response(discussion_service.open_discussion(request, post_id))
