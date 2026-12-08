#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe: appends its arguments to $FAKE_TDD_EXE_CALLS and
# prints what `_1p fetch --pypi-uv-publish` would.

printf '%s\n' "$*" >> "$FAKE_TDD_EXE_CALLS"
printf 'export UV_PUBLISH_USERNAME=__token__\n'
printf "export UV_PUBLISH_PASSWORD='p w'\n"
