"""v1 URL set for stapel-posts (plain paths, no router)."""
from typing import NamedTuple

from django.urls import path

from .views import (
    PostDetailView,
    PostDiscussionView,
    PostHistoryView,
    PostsView,
    PostTransitionView,
)

urlpatterns = [
    path("posts/", PostsView.as_view(), name="posts-list"),
    path("posts/<int:post_id>/", PostDetailView.as_view(), name="posts-detail"),
    path("posts/<int:post_id>/transition/", PostTransitionView.as_view(), name="posts-transition"),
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
