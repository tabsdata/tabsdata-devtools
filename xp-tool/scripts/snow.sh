#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# `tdd xp --post-conn snow`: run after each connection xp creates, for a tabsdata
# Snowflake Native App instance. The twin of snow.ps1, which xp runs under
# PowerShell.
#
# Creating the connection made the app ask for the hosts its connector reaches:
# the specification CON_<CONNECTION_ID>, pending until an administrator approves
# it (Snowsight: the app's Configurations > External access integrations). This
# approves its latest sequence when that one is pending, as `snowplow connect`
# does for every specification of the app -- only this connection's here:
# collections are created several at once, and each run of this script owns one
# specification, so no two runs approve the same one.
#
# Reads one JSON document on stdin -- project, project_id, collection,
# collection_id, connection_id and connection -- and uses only connection_id.
# Runs `tdd admin snow`, the Snowflake CLI as the administrator the
# `adminsnowflake` system holds (TDD_SNOW_SYS names another), whose credentials
# tdd reads with the crypto key the shell exports; this script handles none. The
# app is `tabsdata_dojo`, or TDD_SNOW_APP.

doc=$(cat)
# The id without a JSON tool: xp writes `"connection_id": "<id>"`, before the
# connection itself, so the first one is the one.
id=${doc#*\"connection_id\": \"}
id=${id%%\"*}
case "$id" in
    '' | *[!A-Za-z0-9_]*)
        echo "snow: no connection_id in the document" >&2
        exit 1 ;;
esac
app=${TDD_SNOW_APP:-tabsdata_dojo}
case "$app" in
    '' | *[!A-Za-z0-9_]*)
        echo "snow: TDD_SNOW_APP '$app' is no Snowflake application name" >&2
        exit 1 ;;
esac
spec=CON_$(printf '%s' "$id" | tr '[:lower:]' '[:upper:]')

# tdd is a shell function, which a script cannot call: its executable, in the
# tdd dir xp runs from (TDD_DIR), else one on PATH.
if [ -n "${TDD_DIR:-}" ]; then
    set -- "$TDD_DIR/tdd-venvs/tdd/bin/tdd-exe" --dir "$TDD_DIR" admin snow
elif command -v tdd-exe > /dev/null 2>&1; then
    set -- tdd-exe admin snow
else
    echo "snow: no tdd to run 'tdd admin snow' with: TDD_DIR is not set" >&2
    exit 1
fi
if [ -n "${TDD_SNOW_SYS:-}" ]; then
    set -- "$@" --sys "$TDD_SNOW_SYS"
fi

# What the CLI said when it failed: its JSON error's message, so xp's summary,
# which shows the last line, says why.
said() {
    message=$(printf '%s\n' "$1" | sed -n 's/^[[:space:]]*"error": *"\(.*\)",\{0,1\}[[:space:]]*$/\1/p' | head -n 1)
    message=${message%\\n}
    [ -n "$message" ] && printf ': %s' "$message"
}

# A plain SHOW: it needs no warehouse, which the admin system may not name (a
# pipe over it, `->>`, would). The CLI writes a field a line, so the latest
# sequence of the specification is picked here, a row at a time.
if ! out=$("$@" sql --format JSON -q "show specifications in application $app"); then
    echo "snow: cannot read the specifications of the application $app$(said "$out")" >&2
    exit 1
fi
latest=$(printf '%s\n' "$out" | awk -v spec="$spec" '
    /^[[:space:]]*\{/ { name = ""; seq = ""; st = "" }
    /^[[:space:]]*"name": "/ { v = $0; sub(/^[[:space:]]*"name": "/, "", v); sub(/".*/, "", v); name = toupper(v) }
    /^[[:space:]]*"sequence_number": / { v = $0; sub(/^[[:space:]]*"sequence_number": "?/, "", v); sub(/[^0-9].*/, "", v); seq = v }
    /^[[:space:]]*"status": "/ { v = $0; sub(/^[[:space:]]*"status": "/, "", v); sub(/".*/, "", v); st = v }
    /^[[:space:]]*\}/ { if (name == spec && seq != "" && (best == "" || seq + 0 > best + 0)) { best = seq; state = st } }
    END { if (best != "") print best, state }
')
sequence=${latest%% *}
status=${latest#* }

if [ -z "$sequence" ]; then
    echo "snow: the application $app has no specification $spec: the connection asked for no hosts"
    exit 0
fi
case "$status" in
    APPROVED)
        echo "snow: $spec of the application $app is approved at sequence $sequence"
        exit 0 ;;
    PENDING) ;;
    *)
        echo "snow: $spec of the application $app is ${status:-of no status} at sequence $sequence; only a pending one is approved" >&2
        exit 1 ;;
esac
if ! out=$("$@" sql --format JSON -q "alter application $app approve specification $spec sequence_number = $sequence"); then
    echo "snow: cannot approve $spec of the application $app at sequence $sequence$(said "$out")" >&2
    exit 1
fi
echo "snow: $spec of the application $app approved at sequence $sequence"
