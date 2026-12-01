"""GDPR for stapel-posts.

Erasing an ``account`` hard-deletes the posts the person wrote (their
history goes with them) and blanks their id on the history of posts other
people wrote: a move stays, who made it does not. Assignments to or by
them are blanked the same way.
"""
from __future__ import annotations

from stapel_core.gdpr import GDPRProvider


class PostsGDPRProvider(GDPRProvider):
    section = "posts"

    def export(self, user_id) -> dict:
        from .models import Post, PostStateChange

        user_id = str(user_id)
        return {
            "posts": [
                {
                    "id": post.pk,
                    "scope_key": post.scope_key,
                    "kind": post.kind,
                    "title": post.title,
                    "body": post.body,
                    "images": list(post.images or []),
                    "status": post.status,
                    "state": post.state,
                    "category": post.category,
                    "audience": list(post.audience or []),
                    "scope_seq": post.scope_seq,
                    "created_at": post.created_at.isoformat(),
                }
                for post in Post.objects.filter(author_id=user_id).order_by("id")
            ],
            "state_changes": [
                {
                    "post_id": change.post_id,
                    "from_state": change.from_state,
                    "to_state": change.to_state,
                    "note": change.note,
                    "created_at": change.created_at.isoformat(),
                }
                for change in PostStateChange.objects.filter(actor_id=user_id).order_by("id")
            ],
        }

    def delete(self, user_id) -> None:
        erase_subject("account", user_id)

    anonymize = delete


OWNER = PostsGDPRProvider.section
SUBJECT_TYPES = ("account",)


def erase_subject(subject_type, subject_key, workspace_id=None):
    """Hard-delete one account's posts; blank its id on other history. Idempotent."""
    from django.db import transaction

    from .models import Post, PostAssignment, PostStateChange

    if subject_type != "account" or not subject_key:
        return None
    user_id = str(subject_key)
    with transaction.atomic():
        posts, _ = Post.objects.filter(author_id=user_id).delete()
        blanked = PostStateChange.objects.filter(actor_id=user_id).update(actor_id="")
        Post.objects.filter(assignee_id=user_id).update(assignee_id="")
        for field in ("assignee_id", "previous_assignee_id", "actor_id"):
            blanked += PostAssignment.objects.filter(**{field: user_id}).update(**{field: ""})
    return {"rows_deleted": posts, "moves_blanked": blanked}
