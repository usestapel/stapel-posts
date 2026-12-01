"""0.1.0 rows: published (and blocked) posts get ``published_at = created_at``;
every post gets a ``scope_seq`` in id order per (scope, kind), and the
counters start after the highest number handed out."""
from django.db import migrations


def forwards(apps, schema_editor):
    Post = apps.get_model("posts", "Post")
    PostCounter = apps.get_model("posts", "PostCounter")
    for post in Post.objects.filter(published_at__isnull=True, status__in=["published", "blocked"]).iterator():
        Post.objects.filter(pk=post.pk).update(published_at=post.created_at)
    counters: dict = {}
    for post in Post.objects.filter(scope_seq__isnull=True).order_by("id").iterator():
        key = (post.scope_key, post.kind)
        counters[key] = counters.get(key, 0) + 1
        Post.objects.filter(pk=post.pk).update(scope_seq=counters[key])
    for (scope_key, kind), value in counters.items():
        PostCounter.objects.update_or_create(scope_key=scope_key, kind=kind, defaults={"value": value})


class Migration(migrations.Migration):

    dependencies = [
        ("posts", "0002_publication_audience_assignment"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
