"""v1 URL set for stapel-posts (plain paths, no router)."""
from typing import NamedTuple

from django.urls import path

from .views import (
    AudiencePreviewView,
    KindsView,
    PostAssigneesView,
    PostAssignmentsView,
    PostAssignView,
    PostDetailView,
    PostPublicationView,
    PostDiscussionView,
    PostReachView,
    PostHistoryView,
    PostsView,
    PostTransitionView,
)

urlpatterns = [
    path("posts/", PostsView.as_view(), name="posts-list"),
    path("posts/kinds/", KindsView.as_view(), name="posts-kinds"),
    path("posts/audience/", AudiencePreviewView.as_view(), name="posts-audience"),
    path("posts/<int:post_id>/", PostDetailView.as_view(), name="posts-detail"),
    path("posts/<int:post_id>/transition/", PostTransitionView.as_view(), name="posts-transition"),
    path("posts/<int:post_id>/publication/", PostPublicationView.as_view(), name="posts-publication"),
    path("posts/<int:post_id>/reach/", PostReachView.as_view(), name="posts-reach"),
    path("posts/<int:post_id>/assign/", PostAssignView.as_view(), name="posts-assign"),
    path("posts/<int:post_id>/assignees/", PostAssigneesView.as_view(), name="posts-assignees"),
    path("posts/<int:post_id>/assignments/", PostAssignmentsView.as_view(), name="posts-assignments"),
    path("posts/<int:post_id>/history/", PostHistoryView.as_view(), name="posts-history"),
    path("posts/<int:post_id>/discussion/", PostDiscussionView.as_view(), name="posts-discussion"),
]


class GateEntry(NamedTuple):
    """One gated URL block: which flags gate which url patterns."""

    name: str
    flags: tuple
    patterns: tuple


#: No axis unmounts an endpoint (WRITE_REQUIRES_ACCOUNT is behavioural), so
#: the surface is one always-on block.
GATE_REGISTRY: dict = {
    "posts.api": GateEntry("posts.api", (), tuple(urlpatterns)),
}
