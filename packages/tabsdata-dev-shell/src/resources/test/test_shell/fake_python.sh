#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for a tdd dir env's python: the test's own interpreter, whose venv
# has the shell package (a symlink would leave the venv behind).

exec "$FAKE_PYTHON" "$@"
