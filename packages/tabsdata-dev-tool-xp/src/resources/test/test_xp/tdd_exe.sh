#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe under the snow --post-conn script: logs its arguments,
# a call a line, to $FAKE_CALLS, and answers a query of the specifications with
# $FAKE_SPEC, or with $FAKE_SPEC_AFTER once an approval was asked for, when that
# is set; when the answer is FAIL, it fails with an error as the Snowflake CLI
# writes one. An approval fails as the CLI does when $FAKE_APPROVE is FAIL.

answer=$FAKE_SPEC
if [ -n "${FAKE_SPEC_AFTER:-}" ] && grep -q 'approve specification' "$FAKE_CALLS" 2>/dev/null; then
    answer=$FAKE_SPEC_AFTER
fi
echo "$*" >> "$FAKE_CALLS"
case "$*" in
    *"approve specification"*)
        if [ "${FAKE_APPROVE:-}" = FAIL ]; then
            printf '%s\n' '{' \
                '    "error": "003001 (42501): Insufficient privileges to operate on application.\n",' \
                '    "type": "CliSqlError",' \
                '    "exit_code": 1' \
                '}'
            exit 1
        fi ;;
    *"show specifications"*)
        if [ "$answer" = FAIL ]; then
            printf '%s\n' '{' \
                '    "error": "000606 (57P03): No active warehouse selected in the current session.\n",' \
                '    "type": "CliSqlError",' \
                '    "exit_code": 1' \
                '}'
            echo "snow exited with status 1" >&2
            exit 1
        fi
        printf '%s\n' "$answer" ;;
esac
