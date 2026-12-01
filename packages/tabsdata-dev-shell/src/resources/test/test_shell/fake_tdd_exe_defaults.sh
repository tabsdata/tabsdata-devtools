#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe behind the tdd function: `--defaults badtool ...` fails
# as an invalid <command>.toml does, any other `--defaults` resolves to nothing,
# and a command is recorded in $FAKE_TDD_EXE_CALLS, failing with status 3 when
# its first argument is `fail`.

if [ "$1" = --defaults ]; then
    if [ "$2" = badtool ]; then
        echo "badtool.toml: unknown option --nope" >&2
        exit 1
    fi
    exit 0
fi
printf '%s\n' "$*" >> "$FAKE_TDD_EXE_CALLS"
[ "$2" = fail ] && exit 3
exit 0
