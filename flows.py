"""Business flows of stapel-posts (stapel_core.flows).

The Flow objects live here; HTTP steps are attached in ``views.py`` with
``@flow_step``. Literals are the canonical English source texts; i18n keys
are derived (``flow.<id>.title`` / ``.step.<order>.note``).
"""
from stapel_core.flows import Flow

PUBLISH = Flow(
    "posts.publish",
    title="Publish a post",
    description=(
        "A member of a space writes a short post of a kind they may write — an "
        "announcement, a request, a note: an optional title, text and optional "
        "pictures with a chosen cover. Members of the space read it and discuss "
        "it in its chat room; the author edits or deletes it."
    ),
    actors=["Member", "Writer of a restricted kind (e.g. the board for news)"],
)
PUBLISH.human(order=1, note="The member opens the composer")
PUBLISH.action("posts.post.created", order=11, note="The new post is announced (identity only)")
PUBLISH.action("posts.post.published", order=12,
               note="The post reaches its audience; an important one is announced once")
PUBLISH.action("posts.post.reach_changed", order=14, note="The change of who reads the post is announced")

TRACK = Flow(
    "posts.track",
    title="Track a request",
    description=(
        "A post whose kind has a lifecycle starts in its initial status; a "
        "processor moves it along the allowed transitions with an optional note, "
        "every move is kept in its history and the author is notified."
    ),
    actors=["Author", "Processor (holder of the lifecycle's transition capability)"],
)
TRACK.human(order=1, note="The processor opens the request")
TRACK.action("posts.post.state_changed", order=6, note="The status change is announced")
TRACK.action("posts.post.assigned", order=7, note="The assignment is announced")
