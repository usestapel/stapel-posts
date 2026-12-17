"""Single-module Django settings shared by the test suite and contract emission.

One copy, so the harness that emits ``docs/schema.json`` and the tests that
prove it can never drift in INSTALLED_APPS or comm config. The production
``REST_FRAMEWORK`` (exception handler, schema class) is used by both: the
error envelope the tests assert is the one a host serves.
"""
from __future__ import annotations


def settings_kwargs(
    *,
    root_urlconf: str = "stapel_posts.tests.urls",
    contract: bool = False,
    with_cdn: bool = False,
) -> dict:
    rest_framework = {
        "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
        "DEFAULT_SCHEMA_CLASS": "stapel_core.django.openapi.schemas.PermissionAwareAutoSchema",
        "EXCEPTION_HANDLER": "stapel_core.django.api.errors.stapel_exception_handler",
    }
    if contract:
        rest_framework.update({
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "stapel_core.django.jwt.authentication.JWTCookieAuthentication",
            ],
            "DEFAULT_PERMISSION_CLASSES": [
                "stapel_core.django.api.permissions.IsServiceRequest",
                "stapel_core.django.api.permissions.IsSuperUser",
            ],
            "DEFAULT_RENDERER_CLASSES": [
                "rest_framework.renderers.JSONRenderer",
                "rest_framework.renderers.BrowsableAPIRenderer",
            ],
        })
    kwargs = dict(
        DATABASES=_databases(),
        SECRET_KEY="test-secret-key-not-for-production",
        INSTALLED_APPS=[
            "django.contrib.contenttypes",
            "django.contrib.auth",
            "django.contrib.sessions",
            "django.contrib.admin",
            "django.contrib.messages",
            "stapel_core.django.apps.CommonDjangoConfig",
            "stapel_core.django.users",
            "rest_framework",
            "drf_spectacular",
            "stapel_posts",
        ],
        AUTH_USER_MODEL="users.User",
        DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
        USE_TZ=True,
        ROOT_URLCONF=root_urlconf,
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
        STAPEL_BUS_BACKEND="stapel_core.bus.backends.memory.MemoryBus",
        STAPEL_COMM={
            "OUTBOX_ENABLED": False,
            "ACTION_TRANSPORT": "inprocess",
            "VALIDATE_SCHEMAS": True,
        },
        TEMPLATES=[{
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "APP_DIRS": True,
            "OPTIONS": {"context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]},
        }],
        MIDDLEWARE=[
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.contrib.messages.middleware.MessageMiddleware",
        ],
        # Unmigrated users table on SQLite (fast); PostgreSQL checks the
        # foreign keys of a synced table at once, so it runs the migrations.
        MIGRATION_MODULES={} if _databases()["default"]["ENGINE"].endswith("postgresql") else {"users": None},
        REST_FRAMEWORK=rest_framework,
    )
    if with_cdn:
        # The suite proves its media claims against the real CDN (stapel_cdn.testing);
        # the contract emission stays {posts + core}.
        import tempfile

        kwargs["INSTALLED_APPS"] = [*kwargs["INSTALLED_APPS"], "stapel_cdn"]
        # REQUIRE_DECODER off: the proofs need the claim path, not libvips on the runner
        kwargs["STAPEL_CDN"] = {"ASSET_TYPES": ("post",), "REQUIRE_DECODER": False}
        kwargs["MEDIA_ROOT"] = tempfile.mkdtemp(prefix="stapel_posts_media_")
        if kwargs["MIGRATION_MODULES"]:
            kwargs["MIGRATION_MODULES"] = {**kwargs["MIGRATION_MODULES"], "cdn": None}
    return kwargs


def _databases() -> dict:
    """SQLite in memory; PostgreSQL from the libpq PG* variables when
    ``STAPEL_POSTS_TEST_DATABASE=postgres`` (the concurrency tests)."""
    import os

    if os.environ.get("STAPEL_POSTS_TEST_DATABASE") == "postgres":  # noqa: CFG001 — test harness
        return {"default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("PGDATABASE", "posts"),  # noqa: CFG001 — test-harness database, not a module knob
            "USER": os.environ.get("PGUSER", "postgres"),  # noqa: CFG001 — test-harness database, not a module knob
            "PASSWORD": os.environ.get("PGPASSWORD", ""),  # noqa: CFG001 — test-harness database, not a module knob
            "HOST": os.environ.get("PGHOST", "localhost"),  # noqa: CFG001 — test-harness database, not a module knob
            "PORT": os.environ.get("PGPORT", "5432"),  # noqa: CFG001 — test-harness database, not a module knob
        }}
    return {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}


#: Forced on drf-spectacular's singleton so a single-module instance derives
#: the same operation ids as a multi-module aggregate.
CODEGEN_SCHEMA_PATH_PREFIX = "/"


def enum_name_overrides() -> dict:
    """Stable enum component names (stapel-schema-lint SCH004). Called after
    ``django.setup()``."""
    from stapel_posts.kinds import NOTE_POLICIES, REACHES, READ_POLICIES, TITLE_POLICIES
    from stapel_posts.models import ContentStatus, HistoryAxis
    from stapel_posts.serializers import IMAGE_META_STATUSES
    from stapel_posts.services.posts import ATTENTION_BUCKETS
    from stapel_posts.services.publication import STATUS_REASONS

    return {
        "ContentStatusEnum": ContentStatus,
        "HistoryAxisEnum": HistoryAxis,
        "ImageMetaStatusEnum": list(IMAGE_META_STATUSES),
        "NotePolicyEnum": list(NOTE_POLICIES),
        # title and extra share one value set (required | optional | none):
        # drf-spectacular names an enum by its values, so one name serves both.
        "PresencePolicyEnum": list(TITLE_POLICIES),
        "AttentionBucketEnum": list(ATTENTION_BUCKETS),
        "StatusReasonEnum": list(STATUS_REASONS),
        "ReachEnum": list(REACHES),
        "ReadPolicyEnum": list(READ_POLICIES),
    }
