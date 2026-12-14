#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe under the snow --post-conn script: logs its arguments,
# a call a line, to $FAKE_CALLS, and answers a query of the specifications with
# $FAKE_SPEC; when that is FAIL, it fails with an error as the Snowflake CLI
# writes one.

echo "$*" >> "$FAKE_CALLS"
case "$*" in
    *"show specifications"*)
        if [ "$FAKE_SPEC" = FAIL ]; then
            printf '%s\n' '{' \
                '    "error": "000606 (57P03): No active warehouse selected in the current session.\n",' \
                '    "type": "CliSqlError",' \
                '    "exit_code": 1' \
                '}'
            echo "snow exited with status 1" >&2
            exit 1
        fi
        printf '%s\n' "$FAKE_SPEC" ;;
esac
