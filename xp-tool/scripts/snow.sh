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
# it (Snowsight: the app's Configurations > External access integrations); the
# project's secrets make it ask for theirs, PRJ_<PROJECT_ID>. This approves the
# latest sequence of each when that one is pending, as `snowplow connect` does
# for every specification of the app -- only this connection's and its
# project's here. Collections are created several at once, so two runs may
# approve the project's together: an approval that fails while the
# specification reads approved is taken as done. Each is then read back until
# its latest sequence is approved, approving a newer one the app asked for
# meanwhile, and one the app has yet to ask for is waited for when the
# connection, or the project, declares endpoints: TDD_SNOW_WAIT seconds for
# each (60 by default), reading again every TDD_SNOW_POLL seconds (5). A failed
# check first prints every sequence of the specification Snowflake holds.
#
# Reads one JSON document on stdin -- project, project_id, collection,
# collection_id, connection_id, endpoints, project_endpoints and connection --
# and uses the ids and whether each list of endpoints is empty.
# Runs `tdd admin snow`, the Snowflake CLI as the administrator the
# `adminsnowflake` system holds (TDD_SNOW_SYS names another), whose credentials
# tdd reads with the crypto key the shell exports; this script handles none. The
# app is `tabsdata_dojo`, or TDD_SNOW_APP.

doc=$(cat)

# A field of the document without a JSON tool: xp writes each before the
# connection itself, so the first one is the one.
id_of() {
    value=${doc#*\"$1\": \"}
    [ "$value" = "$doc" ] && return
    printf '%s' "${value%%\"*}"
}

# Whether a list of the document holds anything; a document without it is
# taken as declaring none.
declares() {
    case "$doc" in
        *"\"$1\": ["*)
            listed=${doc#*\"$1\": [}
            case "$listed" in
                ']'*) echo no ;;
                *) echo yes ;;
            esac ;;
        *) echo no ;;
    esac
}

id=$(id_of connection_id)
case "$id" in
    '' | *[!A-Za-z0-9_]*)
        echo "snow: no connection_id in the document" >&2
        exit 1 ;;
esac
project_id=$(id_of project_id)
case "$project_id" in
    *[!A-Za-z0-9_]*)
        echo "snow: the project_id of the document is no id" >&2
        exit 1 ;;
esac
app=${TDD_SNOW_APP:-tabsdata_dojo}
case "$app" in
    '' | *[!A-Za-z0-9_]*)
        echo "snow: TDD_SNOW_APP '$app' is no Snowflake application name" >&2
        exit 1 ;;
esac
wait=${TDD_SNOW_WAIT:-60}
poll=${TDD_SNOW_POLL:-5}
for value in "$wait" "$poll"; do
    case "$value" in
        '' | *[!0-9]*)
            echo "snow: TDD_SNOW_WAIT and TDD_SNOW_POLL take whole seconds, not '$value'" >&2
            exit 1 ;;
    esac
done
upper() {
    printf '%s' "$1" | tr '[:lower:]' '[:upper:]'
}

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
# pipe over it, `->>`, would). The CLI writes a field a line, so the
# specification's sequences are read here, a row at a time.
specifications() {
    if ! out=$("$@" sql --format JSON -q "show specifications in application $app"); then
        echo "snow: cannot read the specifications of the application $app$(said "$out")" >&2
        return 1
    fi
    printf '%s\n' "$out"
}

# The latest sequence of $spec and its status, or nothing.
latest() {
    listing=$(specifications "$@") || return 1
    printf '%s\n' "$listing" | awk -v spec="$spec" '
        /^[[:space:]]*\{/ { name = ""; seq = ""; st = "" }
        /^[[:space:]]*"name": "/ { v = $0; sub(/^[[:space:]]*"name": "/, "", v); sub(/".*/, "", v); name = toupper(v) }
        /^[[:space:]]*"sequence_number": / { v = $0; sub(/^[[:space:]]*"sequence_number": "?/, "", v); sub(/[^0-9].*/, "", v); seq = v }
        /^[[:space:]]*"status": "/ { v = $0; sub(/^[[:space:]]*"status": "/, "", v); sub(/".*/, "", v); st = v }
        /^[[:space:]]*\}/ { if (name == spec && seq != "" && (best == "" || seq + 0 > best + 0)) { best = seq; state = st } }
        END { if (best != "") print best, state }
    '
}

# Every sequence of $spec, oldest first, as Snowflake keeps them: what a failed
# check prints before saying why, so a problematic approval shows what
# Snowflake holds, not only what this script expected.
history() {
    listing=$(specifications "$@") || return
    rows=$(printf '%s\n' "$listing" | awk -v spec="$spec" '
        function field(line, key,    v) { v = line; sub("^[[:space:]]*\"" key "\": \"?", "", v); sub("\"?,?[[:space:]]*$", "", v); return v }
        /^[[:space:]]*\{/ { name = ""; seq = ""; st = ""; asked = ""; changed = ""; hosts = "" }
        /^[[:space:]]*"name": "/ { name = toupper(field($0, "name")) }
        /^[[:space:]]*"sequence_number": / { seq = field($0, "sequence_number") }
        /^[[:space:]]*"status": "/ { st = field($0, "status") }
        /^[[:space:]]*"requested_on": / { asked = field($0, "requested_on") }
        /^[[:space:]]*"status_updated_on": / { changed = field($0, "status_updated_on") }
        /^[[:space:]]*"definition": / { hosts = $0; if (match(hosts, /HOST_PORTS[^]]*]/)) { hosts = substr(hosts, RSTART, RLENGTH); gsub(/\\"/, "", hosts); sub(/^HOST_PORTS[^[]*/, "", hosts) } else { hosts = "" } }
        /^[[:space:]]*\}/ { if (name == spec) printf "%012d sequence %s: %s, requested %s, status changed %s, hosts %s\n", seq, seq, st, asked, changed, hosts }
    ' | sort | cut -c14-)
    if [ -z "$rows" ]; then
        echo "snow: the application $app holds no sequence of $spec" >&2
        return
    fi
    echo "snow: what the application $app holds for $spec:" >&2
    printf '%s\n' "$rows" | sed 's/^/snow:   /' >&2
}

# Approve the latest sequence of $spec until it reads approved; $hosts says
# whether the app is to ask for one at all.
settle() {
    approved=
    waited=0
    while :; do
        found=$(latest "$@") || return 1
        sequence=${found%% *}
        status=${found#* }
        if [ -z "$sequence" ]; then
            if [ "$hosts" = no ]; then
                echo "snow: the application $app has no specification $spec: $owner asked for no hosts"
                return 0
            fi
            state="not asked for yet"
        else
            case "$status" in
                APPROVED)
                    echo "snow: $spec of the application $app is approved at sequence $sequence"
                    return 0 ;;
                PENDING)
                    if [ "$sequence" != "$approved" ]; then
                        if out=$("$@" sql --format JSON -q "alter application $app approve specification $spec sequence_number = $sequence"); then
                            echo "snow: $spec of the application $app approved at sequence $sequence"
                        else
                            again=$(latest "$@") || return 1
                            if [ "$again" != "$sequence APPROVED" ]; then
                                history "$@"
                                echo "snow: cannot approve $spec of the application $app at sequence $sequence$(said "$out")" >&2
                                return 1
                            fi
                            echo "snow: $spec of the application $app was approved at sequence $sequence meanwhile"
                        fi
                        approved=$sequence
                    fi
                    state="pending at sequence $sequence" ;;
                *)
                    history "$@"
                    echo "snow: $spec of the application $app is ${status:-of no status} at sequence $sequence; only a pending one is approved" >&2
                    return 1 ;;
            esac
        fi
        if [ "$waited" -ge "$wait" ]; then
            history "$@"
            echo "snow: $spec of the application $app is still $state after ${wait}s" >&2
            return 1
        fi
        sleep "$poll"
        waited=$((waited + poll))
    done
}

spec=CON_$(upper "$id")
hosts=$(declares endpoints)
owner="the connection"
settle "$@" || exit 1
if [ -n "$project_id" ] && [ "$(declares project_endpoints)" = yes ]; then
    spec=PRJ_$(upper "$project_id")
    hosts=yes
    owner="the project"
    settle "$@" || exit 1
fi
