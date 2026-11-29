"""Row factories for the posts tests."""
from stapel_posts.models import Post


def make_post(author, kind="post", scope_key="ws-1", **extra):
    extra.setdefault("body", "hello")
    return Post.objects.create(
        author_id=str(getattr(author, "pk", author)), kind=kind, scope_key=scope_key, **extra
    )
