#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe: appends its arguments to $FAKE_TDD_EXE_CALLS and
# prints what `_1p fetch --crypto` would, or what `system info --format export
# --prefix PREFIX --key KEY` would for the system it is asked about.

printf '%s\n' "$*" >> "$FAKE_TDD_EXE_CALLS"
if [ "$1" = _1p ]; then
    printf 'export _TDD_CRYPTO_KEY=fetched-crypto-key\n'
    exit 0
fi
sys=""
prefix=""
key=""
while [ $# -gt 0 ]; do
    [ "$1" = --sys ] && sys=$2
    [ "$1" = --prefix ] && prefix=$2
    [ "$1" = --key ] && key=$2
    shift
done
printf "export %s__%s='sk %s'\n" "$prefix" "$key" "$sys"
