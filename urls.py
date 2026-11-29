"""Root URLconf for stapel-posts — v1 canon mount.

The host mounts the module under ``posts/api/``; this module contributes
the ``v1/`` segment:

    path("posts/api/", include("stapel_posts.urls"))   # -> /posts/api/v1/...
"""
from django.urls import include, path

from stapel_posts.urls_v1 import GATE_REGISTRY  # noqa: F401  (re-export)

urlpatterns = [
    path("v1/", include("stapel_posts.urls_v1")),
]
