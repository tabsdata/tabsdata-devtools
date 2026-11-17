#
# Copyright 2026 Tabsdata Inc.
#

"""Stop a system tdd runs, keeping it for `restart`.

A container is stopped, a native server shut down; both keep their data and
come back with `restart`. Every other system -- a cloud instance, a service, a
credential -- is not tdd's to stop, and the verb is a no-op for it rather than
an error, so `stop --sys ALL` works on a store that holds both kinds."""

from __future__ import annotations

import argparse

from tabsdata_dev.common.systems import cli, console, ssh


def add_arguments(parser: argparse.ArgumentParser) -> None:
    cli.add_sys(parser)
    cli.add_sys_dir(parser)
    cli.add_manifest(parser, "stop")


def run(ctx: cli.Context) -> int:
    assert ctx.info is not None
    if ssh.is_tunnelled(ctx.info.meta):
        # The container is the far host's to stop; all this end owns is the
        # tunnel, and closing that is what `destroy` does.
        console.warn(f"'{ctx.name}' is reached over an ssh tunnel — nothing to stop")
        return 0
    if not ctx.system.supports_restart:
        console.good(
            f"system '{ctx.name}' ({ctx.system.slug}) is not run by tdd — "
            f"nothing to stop"
        )
        return 0
    done = ctx.system.stop_system(ctx.info.meta)
    console.good(f"{done or 'stopped'} system '{ctx.name}'")
    return 0
