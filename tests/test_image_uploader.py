"""Whose files a post stores, against the installed stapel-cdn (its real
``cdn.ownership``, ``cdn.describe_many`` and claims)."""
import contextlib
import hashlib
import json
from importlib.metadata import version

import pytest
from django.core.files.base import ContentFile

from stapel_posts.models import Post
from stapel_posts.services import media as posts_media

from .factories import make_post
from .helpers import V1, key
from .test_posts import kinds  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def editors(kinds, settings):  # noqa: F811
    """Holders of ``posts.moderate`` edit anybody's plain post."""
    settings.STAPEL_POSTS = {
        **settings.STAPEL_POSTS,
        "KINDS": {**settings.STAPEL_POSTS["KINDS"], "post": {"moderate_capability": "posts.moderate"}},
    }

#: From stapel-cdn 0.37 a file is deleted by age on its uploader's own claim only,
#: and a call that names nobody gets no link of a private file.
OWNED_CLAIMS = tuple(int(p) for p in version("stapel-cdn").split(".")[:2]) >= (0, 37)


def private_file(owner, text="a", name="a.pdf"):
    """The ref of a private document that ``owner`` uploaded as ``name``."""
    from stapel_cdn.models import File

    data = text.encode()
    digest = hashlib.sha256(data).hexdigest()
    row = File(file_hash=digest, original_filename=name, file_extension=".pdf",
               mime_type="application/pdf", original_size=len(data), uploaded_by=owner)
    row.original.save(name, ContentFile(data), save=False)
    row.save()
    return f"file/{digest}"


def voice(owner, text="a"):
    """The ref of a voice recording that ``owner`` uploaded."""
    from stapel_cdn.models import Audio

    data = text.encode()
    digest = hashlib.sha256(data).hexdigest()
    row = Audio(file_hash=digest, original_filename="a.ogg", file_extension=".ogg",
                mime_type="audio/ogg", original_size=len(data), uploaded_by=owner)
    row.original.save("a.ogg", ContentFile(data), save=False)
    row.save()
    return f"audio/{digest}"


def picture(owner, text="a"):
    """The ref of a public picture that ``owner`` uploaded."""
    from stapel_cdn.models import Image

    data = text.encode()
    digest = hashlib.sha256(data).hexdigest()
    row = Image(type="post", file_hash=digest, original_filename="a.jpg", file_extension=".jpg",
                original_size=len(data), uploaded_by=owner)
    row.original.save("a.jpg", ContentFile(data), save=False)
    row.save()
    return f"post/{digest}"


def rows(ref):
    from stapel_cdn.models import File

    return File.objects.filter(file_hash=ref.split("/")[1])


@pytest.fixture
def ownership(monkeypatch):
    """``ownership(fn)`` puts ``fn`` in the place of ``cdn.ownership``; the calls are kept.
    ``before`` runs ahead of each answer."""
    from stapel_core.comm import function_registry

    real = function_registry._providers["cdn.ownership"]
    calls = []

    def install(fn=None, before=None):
        def answer(payload):
            calls.append(payload)
            if before is not None:
                before(payload)
            return (fn or real)(payload)
        monkeypatch.setitem(function_registry._providers, "cdn.ownership", answer)
        return calls
    return install


@pytest.fixture
def described(monkeypatch):
    """The payloads of ``cdn.describe_many``."""
    from stapel_core.comm import function_registry

    real, calls = function_registry._providers["cdn.describe_many"], []
    monkeypatch.setitem(function_registry._providers, "cdn.describe_many",
                        lambda p: calls.append(p) or real(p))
    return calls


@pytest.fixture
def on_commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


def _post(client, **body):
    return client.post(f"{V1}/posts/", {"kind": "post", "body": "x", **body}, format="json")


def _down(payload):
    raise RuntimeError("cdn is down")


# ── the write ─────────────────────────────────────────────────────────────


def test_an_own_upload_is_stored_and_somebody_elses_is_not(kinds, user, other_user, client_for):  # noqa: F811
    kinds.add(user)
    own, foreign = private_file(user, "own"), private_file(other_user, "foreign")
    assert _post(client_for(user), images=[own]).status_code == 201
    for refs in ([foreign], [own, foreign], ["file/" + "0" * 64]):
        r = _post(client_for(user), images=refs)
        assert (r.status_code, key(r)) == (403, "error.403.posts_image_not_owned")
    assert Post.objects.count() == 1


@pytest.mark.parametrize("answer", [
    _down, lambda p: {}, lambda p: {"items": []},
    lambda p: {"items": [{"ref": r, "exists": True, "owner_id": "1", "visibility": "public"} for r in p["refs"]]},
])
def test_no_complete_answer_is_503_and_the_repeat_stores_once(kinds, user, client_for, ownership, answer):  # noqa: F811
    kinds.add(user)
    ref = private_file(user)
    ownership(answer)
    body = {"images": [ref], "client_key": "k1"}
    r = _post(client_for(user), **body)
    assert (r.status_code, key(r)) == (503, "error.503.posts_image_unavailable")
    post = make_post(user)
    r = client_for(user).patch(f"{V1}/posts/{post.pk}/", {"images": [ref], "title": "new"}, format="json")
    assert r.status_code == 503
    post.refresh_from_db()
    assert (post.images, post.title, Post.objects.count()) == ([], "", 1)
    ownership()
    assert [_post(client_for(user), **body).status_code for _ in range(2)] == [201, 200]


def test_an_edit_asks_about_new_refs_only(kinds, user, other_user, client_for, ownership):  # noqa: F811
    kinds.add(user)
    kinds.add(other_user, "posts.moderate")
    old, foreign, own = private_file(other_user, "1"), private_file(other_user, "2"), private_file(user, "3")
    post = make_post(user, images=[old], cover=old)
    url = f"{V1}/posts/{post.pk}/"
    calls = ownership()
    r = client_for(user).patch(url, {"images": [foreign, old]}, format="json")
    assert (r.status_code, key(r)) == (403, "error.403.posts_image_not_owned")
    assert client_for(user).patch(url, {"images": [own, old]}, format="json").status_code == 200
    assert [c["refs"] for c in calls if c["owner_id"] == str(user.pk)][:2] == [[foreign], [own]]
    # with the CDN silent, what the post holds can be kept, reordered and dropped, by an editor too
    ownership(_down)
    for who, body in ((user, {"images": [old, own], "cover": own}), (other_user, {"images": [own], "title": "t"}),
                      (other_user, {"title": "u"})):
        assert client_for(who).patch(url, body, format="json").status_code == 200, body
    # a ref that was dropped is a new one again
    assert client_for(user).patch(url, {"images": [old]}, format="json").status_code == 503


@pytest.mark.django_db(transaction=True)
def test_an_edit_asks_before_it_locks_the_post(kinds, user, client_for, ownership):  # noqa: F811
    from django.db import connection

    kinds.add(user)
    old, own = private_file(user, "old"), private_file(user, "own")
    post = make_post(user, images=[old])
    open_transactions = []
    calls = ownership(before=lambda p: open_transactions.append(connection.in_atomic_block))
    r = client_for(user).patch(f"{V1}/posts/{post.pk}/", {"images": [old, own]}, format="json")
    assert r.status_code == 200
    assert [c["refs"] for c in calls if c["owner_id"]] == [[own]]
    assert open_transactions and not any(open_transactions)


@pytest.mark.django_db(transaction=True)
def test_an_edit_asks_again_when_the_post_changed_meanwhile(kinds, user, other_user, client_for, ownership):  # noqa: F811
    from stapel_posts.services.access import request_for
    from stapel_posts.services.posts import update_post

    kinds.add(user)
    kinds.add(other_user, "posts.moderate")
    old, foreign, own = private_file(user, "old"), private_file(user, "foreign"), private_file(other_user, "own")
    post = make_post(user, images=[old, foreign])
    url = f"{V1}/posts/{post.pk}/"

    def hold(refs):
        row = Post.objects.get(pk=post.pk)
        row.images = refs
        row.save(update_fields=["images"])

    # the first question is about the new ref; meanwhile another edit takes a held one out
    calls = ownership(before=lambda p: hold([old]))
    r = client_for(other_user).patch(url, {"images": [old, foreign, own]}, format="json")
    assert (r.status_code, key(r)) == (403, "error.403.posts_image_not_owned")
    assert [c["refs"] for c in calls] == [[own], [old, foreign]] and Post.objects.get(pk=post.pk).images == [old]
    # the second question covers the whole request: whatever changes then, there is no third
    hold([old, foreign])
    calls.clear()
    ownership(before=lambda p: hold([old] if len(calls) == 1 else []))
    more = private_file(user, "more")
    assert update_post(request_for(user), post.pk, images=[old, foreign, more]).images == [old, foreign, more]
    assert [c["refs"] for c in calls] == [[more], [old, foreign]]


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("outer", [False, True])
def test_the_post_is_not_locked_while_the_cdn_is_asked(kinds, user, client_for, ownership, outer):  # noqa: F811
    """Two edits at once: the second one ends while the first one's question is open."""
    import threading

    from django.db import connection, connections, transaction

    from stapel_posts.services.access import request_for
    from stapel_posts.services.posts import update_post

    if connection.vendor != "postgresql":
        pytest.fail("run with STAPEL_POSTS_TEST_DATABASE=postgres (marker 'postgres')")
    kinds.add(user)
    old, first, second = (private_file(user, t) for t in ("old", "first", "second"))
    post = make_post(user, images=[old])
    done = []

    def other_edit():
        try:
            with transaction.atomic(), connection.cursor() as c:
                c.execute("SET LOCAL lock_timeout = '2s'")
                Post.objects.select_for_update().get(pk=post.pk)
            done.append(update_post(request_for(user), post.pk, images=[old, second]).images)
        except Exception as exc:  # noqa: BLE001
            done.append(exc)
        finally:
            connections.close_all()

    def meanwhile(payload):
        if payload["refs"] == [first]:
            t = threading.Thread(target=other_edit)
            t.start()
            t.join(20)

    ownership(before=meanwhile)
    # the caller's own transaction (ATOMIC_REQUESTS) does not keep the row either
    with transaction.atomic() if outer else contextlib.nullcontext():
        update_post(request_for(user), post.pk, images=[old, first])
    assert done == [[old, second]]
    assert Post.objects.get(pk=post.pk).images == [old, first]
    assert [bool(rows(r).get().refs) for r in (old, first, second)] == [True, True, False]


def test_a_picture_of_a_service_pool(kinds, user, client_for):  # noqa: F811
    """stapel-cdn before 0.37 does not say ``shared``."""
    kinds.add(user)
    r = _post(client_for(user), images=[picture(None)])
    assert r.status_code == (201 if OWNED_CLAIMS else 403)


def test_a_shared_file_is_stored(kinds, user, client_for, ownership):  # noqa: F811
    kinds.add(user)
    ownership(lambda p: {"items": [{"ref": r, "exists": True, "owner_id": None, "owned": False,
                                    "shared": True, "visibility": "public"} for r in p["refs"]]})
    assert _post(client_for(user), images=["post/abc"]).status_code == 201


def test_without_a_cdn_nothing_is_asked(kinds, user, client_for, without_cdn):  # noqa: F811
    kinds.add(user)
    r = _post(client_for(user), images=["image/a"])
    assert r.status_code == 201
    assert r.json()["images"][0]["meta_reason"] == "cdn_unavailable"


def test_a_cdn_is_seen_in_the_routes_and_assumed_over_a_bus(settings, without_cdn):
    comm = dict(settings.STAPEL_COMM)
    assert posts_media.cdn_configured() is False
    settings.STAPEL_COMM = {**comm, "FUNCTION_TRANSPORT": "http", "FUNCTION_ROUTES": {"cdn.": "http://cdn"}}
    assert posts_media.cdn_configured() is True
    settings.STAPEL_COMM = {**comm, "FUNCTION_TRANSPORT": "nats"}
    assert posts_media.cdn_configured() is True
    settings.STAPEL_POSTS = {"MEDIA_FUNCTION": ""}
    assert posts_media.cdn_configured() is False


def test_the_check_names_a_cdn_without_ownership(monkeypatch):
    from stapel_core.comm import function_registry
    from stapel_posts.checks import check_image_ownership

    assert check_image_ownership(None) == []
    monkeypatch.delitem(function_registry._providers, "cdn.ownership")
    assert [w.id for w in check_image_ownership(None)] == ["stapel_posts.W006"]
    for name in ("cdn.describe", "cdn.describe_many"):
        monkeypatch.delitem(function_registry._providers, name)
    assert check_image_ownership(None) == []


def test_a_server_side_caller_vouches(kinds, user, other_user, on_commit, ownership):  # noqa: F811
    from stapel_posts.services.access import request_for
    from stapel_posts.services.posts import create_post, update_post

    kinds.add(user)
    ref, more = private_file(other_user), private_file(other_user, "more")
    calls = ownership()
    with on_commit():
        post, _ = create_post(request_for(user), kind="post", body="x", images=[ref], images_vouched=True)
        update_post(request_for(user), post.pk, images=[ref, more], images_vouched=True)
    assert calls == [] and [rows(r).get().refs for r in (ref, more)] == [[f"posts/post/{post.pk}"]] * 2


# ── the claims ────────────────────────────────────────────────────────────


@pytest.fixture
def claims(monkeypatch):
    """The payloads of the claims, in the order in which they are published."""
    import stapel_core.bus as bus

    real, seen = bus.publish, []

    def publish(topic, event, *args, **kwargs):
        if event.event_type == "cdn.ref.sync":
            seen.append(event.payload)
        return real(topic, event, *args, **kwargs)
    monkeypatch.setattr(bus, "publish", publish)
    return seen


def by_age(*refs):
    """Those of ``refs`` that the CDN deletes by age with its default TTLs."""
    from datetime import timedelta

    from django.utils import timezone
    from stapel_cdn.services import sweep_unclaimed

    found = sweep_unclaimed(now=timezone.now() + timedelta(days=999), dry_run=True)["candidate_refs"]
    return [ref for ref in refs if ref in found]


def test_a_post_sends_one_claim_per_write(kinds, user, other_user, client_for, on_commit, claims):  # noqa: F811
    """What 0.4.0 sent, field for field: no uploader, whoever adds the file."""
    kinds.add(user)
    kinds.add(other_user, "posts.moderate")
    mine, theirs = private_file(user, "own"), private_file(other_user, "added")
    both = sorted((mine, theirs))
    with on_commit():
        r = _post(client_for(user), images=[mine])
        assert r.status_code == 201 and claims == [] and rows(mine).get().refs == []
    pk = r.json()["id"]
    url = f"{V1}/posts/{pk}/"
    for client, refs in ((client_for(other_user), [mine, theirs]), (client_for(other_user), [mine, theirs]),
                         (client_for(user), [theirs])):
        with on_commit():
            assert client.patch(url, {"images": refs}, format="json").status_code == 200
    for _ in range(2):
        with on_commit():
            client_for(user).delete(url)
    entity = {"service": "posts", "entity_type": "post", "entity_id": str(pk)}
    assert claims == [
        {**entity, "old_hashes": [], "new_hashes": [mine]},
        {**entity, "old_hashes": [], "new_hashes": both},
        {**entity, "old_hashes": [], "new_hashes": both},
        {**entity, "old_hashes": [mine], "new_hashes": [theirs]},
        {**entity, "old_hashes": [theirs], "new_hashes": []},
    ]
    assert [rows(ref).get().refs for ref in both] == [[], []]


def test_a_refused_write_sends_no_claim(kinds, user, other_user, client_for, on_commit, claims):  # noqa: F811
    kinds.add(user)
    with on_commit():
        assert _post(client_for(user), images=[private_file(other_user)]).status_code == 403
    assert claims == []


def test_a_released_file_is_kept_from_cdn_037(kinds, user, client_for, on_commit):  # noqa: F811
    """In whatever order the claims of two edits arrive. Before 0.37 a file
    without a claim is deleted by age."""
    from stapel_cdn.services import apply_ref_sync

    kinds.add(user)
    shown, dropped = private_file(user, "shown"), private_file(user, "dropped")
    with on_commit():
        pk = _post(client_for(user), images=[shown, dropped]).json()["id"]
    with on_commit():
        assert client_for(user).patch(f"{V1}/posts/{pk}/", {"images": [shown]}, format="json").status_code == 200
    assert (rows(shown).get().refs, rows(dropped).get().refs) == ([f"posts/post/{pk}"], [])
    assert by_age(shown, dropped) == ([] if OWNED_CLAIMS else [dropped])
    # the release of an edit that a later one has taken back, arriving last
    apply_ref_sync("posts", "post", str(pk), old_hashes=[shown], new_hashes=[])
    assert by_age(shown, dropped) == ([] if OWNED_CLAIMS else [shown, dropped])


def test_the_erasure_of_an_editor(kinds, user, other_user, client_for, on_commit):  # noqa: F811
    """stapel-cdn 0.37 keeps the file the editor added while the post holds it,
    without its uploader; before, the erasure is not completed. The post shows it."""
    from stapel_cdn import collection
    from stapel_cdn.gdpr import CDNGDPRProvider
    from stapel_cdn.models import Image

    kinds.add(user)
    kinds.add(other_user, "posts.moderate")
    with on_commit():
        post = make_post(user)
    ref = picture(other_user)
    url = f"{V1}/posts/{post.pk}/"
    with on_commit():
        assert client_for(other_user).patch(url, {"images": [ref]}, format="json").status_code == 200
    if OWNED_CLAIMS:
        CDNGDPRProvider().delete(other_user.pk)
    else:
        with pytest.raises(Exception) as left:
            CDNGDPRProvider().delete(other_user.pk)
        assert type(left.value).__name__ == "MediaStillReferenced"
    assert _image(client_for(user), post)["url"]
    if OWNED_CLAIMS:
        left = Image.objects.filter(file_hash=ref.split("/")[1])
        assert left.get().uploaded_by_id is None
        with on_commit():
            client_for(user).delete(url)
        collection.collect_released()
        assert not left.exists()


@pytest.mark.parametrize("posts_first", [True, False])
def test_the_erasure_of_the_author_takes_the_files(kinds, user, client_for, on_commit, posts_first):  # noqa: F811
    from stapel_cdn.gdpr import CDNGDPRProvider
    from stapel_posts.gdpr import erase_subject

    kinds.add(user)
    ref = private_file(user)
    with on_commit():
        assert _post(client_for(user), images=[ref]).status_code == 201
    if not posts_first and not OWNED_CLAIMS:
        pytest.skip("stapel-cdn before 0.37 waits for the release")
    for step in (0, 1) if posts_first else (1, 0):
        with on_commit():
            CDNGDPRProvider().delete(user.pk) if step else erase_subject("account", str(user.pk))
    assert not rows(ref).exists() or by_age(ref) == [ref]


# ── the read ──────────────────────────────────────────────────────────────


def _image(client, post):
    return client.get(f"{V1}/posts/{post.pk}/").json()["images"][0]


@pytest.mark.parametrize("silence", [None, "down", "empty", "missing", "partial"])
def test_a_page_is_described_as_before_whatever_ownership_says(kinds, user, other_user, client_for,  # noqa: F811
                                                               ownership, described, settings, monkeypatch, silence):
    """Pictures, and documents and voice that are stored public, keep their links.
    A private file has none from stapel-cdn 0.37 on; before, every reader gets it."""
    from django.test import override_settings
    from stapel_core.comm import function_registry

    kinds.add(user)
    kinds.add(other_user)
    private = private_file(user, "private")
    with override_settings(STAPEL_CDN={**settings.STAPEL_CDN, "PRIVATE_MEDIA_PREFIX": ""}):
        refs = [make(who, f"{make.__name__}{who and who.pk}")
                for make in (picture, private_file, voice) for who in (user, other_user, None)]
    posts = [make_post(user, images=[*refs, private], cover=refs[3]), make_post(other_user, images=[refs[4]])]
    calls = []
    if silence == "missing":
        monkeypatch.delitem(function_registry._providers, "cdn.ownership")
    elif silence:
        real = function_registry._providers["cdn.ownership"]
        calls = ownership({"down": _down, "empty": lambda p: {},
                           "partial": lambda p: {"items": real(p)["items"][::2]}}[silence])
    else:
        calls = ownership()
    for who in (user, other_user):
        page = {i["id"]: i for i in client_for(who).get(f"{V1}/posts/").json()["items"]}
        first = page[posts[0].pk]
        assert [bool(i["url"]) for i in first["images"]] == [True] * 9 + [not OWNED_CLAIMS]
        assert first["images"][9]["meta_reason"] == ("not_authorized" if OWNED_CLAIMS else None)
        assert first["cover"] == first["images"][3] and page[posts[1].pk]["images"] == [first["images"][4]]
    assert calls == []
    # one describe for each page, and nobody is named in it
    assert [set(c) for c in described] == [{"refs"}] * 2
    assert all(sorted(c["refs"]) == sorted([*refs, private]) for c in described)


def test_the_schema_gives_a_byte_size_64_bits():
    from pathlib import Path

    docs = Path(__file__).resolve().parent.parent / "docs" / "schema.json"
    sizes = [c["properties"]["bytes"] for c in json.loads(docs.read_text())["components"]["schemas"].values()
             if "bytes" in c.get("properties", {})]
    assert sizes and all(s["format"] == "int64" for s in sizes)
