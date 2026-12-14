#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for a --post-conn script: keeps the document it is handed
# on stdin in $HOOK_OUT, and fails, saying why, when $HOOK_FAIL is set.

cat > "$HOOK_OUT"
if [ -n "${HOOK_FAIL:-}" ]; then
    echo "$HOOK_FAIL" >&2
    exit 3
fi
