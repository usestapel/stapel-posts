"""stapel-posts capabilities.json emitter — thin shim over stapel_tools.capabilities."""
from pathlib import Path

from stapel_tools.capabilities import axis_group_rules, run_capabilities_cli


def main(argv=None):
    from stapel_posts._codegen import _configure

    _configure()
    from stapel_posts.conf import DEFAULTS
    from stapel_posts.urls import GATE_REGISTRY

    # One CTO-facing axis, behavioural (no endpoint is unmounted).
    axes = {"WRITE_REQUIRES_ACCOUNT"}
    return run_capabilities_cli(
        argv,
        repo=Path(__file__).resolve().parent,
        canonical_prefix="/posts/api/v1",
        defaults=DEFAULTS,
        registry=GATE_REGISTRY,
        is_axis=lambda k: k in axes,
        axis_group=axis_group_rules(
            exact={
                "WRITE_REQUIRES_ACCOUNT": "posts.write",
            }
        ),
        prog="stapel-posts-capabilities",
    )


if __name__ == "__main__":
    raise SystemExit(main())
