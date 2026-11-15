#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe: appends its arguments to $FAKE_TDD_EXE_CALLS and
# prints what `system|domain info --format export --prefix PREFIX` would for a
# descriptor with a HOST and a PASSWORD.

printf '%s\n' "$*" >> "$FAKE_TDD_EXE_CALLS"
prefix=""
while [ $# -gt 0 ]; do
    [ "$1" = --prefix ] && prefix=$2
    shift
done
printf 'export %s__HOST=127.0.0.1\n' "$prefix"
printf "export %s__PASSWORD='p w'\n" "$prefix"
