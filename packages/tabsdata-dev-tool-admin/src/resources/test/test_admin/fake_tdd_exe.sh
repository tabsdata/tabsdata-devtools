#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe answering `system info --sys NAME --format json` from
# $FAKE_DESCRIPTORS/<NAME>.json (one line of JSON), as the real one does: an ok
# event carrying the descriptor, or an error for a system the store lacks.

name=$4
file="$FAKE_DESCRIPTORS/$name.json"
if [ -f "$file" ]; then
    printf '{"command": "system-info", "event": "ok", "message": "", "descriptors": [%s]}\n' "$(cat "$file")"
else
    printf '{"command": "system-info", "event": "error", "message": "no system named %s in the store"}\n' "$name"
    exit 1
fi
