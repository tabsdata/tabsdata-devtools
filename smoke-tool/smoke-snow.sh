#!/usr/bin/env bash
#
# Copyright 2026 Tabsdata Inc.
#

# Tabsdata Snowflake smoke test. A full install of tabsdata as a Snowflake
# Native App, as the install guide (server-admin/snowflake-install) does it
# step by step, then the xp suites, then a teardown of everything it made.
#
# Every name this run creates starts with sm_<NAME> (--name): the instance and
# the venv ARE sm_<NAME>; domains and xp instances/projects are sm_<NAME>__<what>.
# In Snowflake, the guide's <NAME> is SM_<NAME>: roles TABSDATA_SM_<NAME>_INS,
# _OWN, _ADM and _USR, the application TABSDATA_SM_<NAME>, its warehouse _WH,
# the Postgres instance _PG, its network policy _PG_POLICY and the database
# _NET that holds the policy's rule.
#
# Three identities act, as in the guide: the account administrator through
# `tdd admin snow` (--sf-admin-sys), and --sf-user as the installer and as the
# owner, through Snowflake CLI connections the run writes into its own
# SNOWFLAKE_HOME -- the user's own config.toml is never read or written.

set -o pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# sourced before the arguments are read, so --help is painted like a tdd command
# shellcheck disable=SC1091
. "$HERE/_common.sh"

# Nothing here is guessed: the run installs the tabsdata release given, as the
# Snowflake user given, whose key it is handed. These are the options
# common_help paints red.
REQUIRED_OPTIONS="--name --td-version --sf-user --sf-private-key"

usage() {
    cat <<'HELP' | common_help "$REQUIRED_OPTIONS"
usage: smoke-snow.sh --name NAME --td-version VERSION --sf-user USER --sf-private-key FILE
                     [--sf-admin-sys SYSTEM] [--sf-package NAME]
                     [--sf-package-version VERSION] [--sf-package-patch N]
                     [--sf-owner-warehouse NAME] [--sf-client-ip ADDRESS]
                     [--uv-index URI]
                     [--storage-domain SYSTEM] [--llm-domain SYSTEM]
                     [--td-extras EXTRAS] [--venv-type uv|pyenv|conda]
                     [--py-version VERSION] [--xp-suites LIST]
                     [--expect-services LIST] [--force] [--keep]
                     [--py-cache-clean] [--profile NAME]
                     [--from-stage N|NAME] [--log FILE] [--tdd-dir DIR]
                     [--verbose]

Tabsdata Snowflake smoke test: tabsdata installed as a Snowflake Native App,
step by step as the install guide has it, the xp suites run on it, and all of it
removed again.

options:
  --name NAME         REQUIRED: the run's name, alphanumeric. Everything created
                      is sm_NAME -- the tdkserver instance and the managed venv --
                      or sm_NAME__<what> (domains, xp instances/projects); in
                      Snowflake, TABSDATA_SM_NAME (the application) and
                      TABSDATA_SM_NAME_<what> (roles, warehouse, Postgres)
  --td-version VERSION
                      REQUIRED: the tabsdata release to install, tabsdata==VERSION;
                      also what the package version defaults to
  --sf-user USER      REQUIRED: the Snowflake user who installs and owns the app
                      and uses tabsdata -- the guide's installing, owner, admin
                      and tabsdata user, all one. It must have a public key set
  --sf-private-key FILE
                      REQUIRED: that user's private key (.p8), which the run's
                      Snowflake CLI connections use (key-pair authentication).
                      It is never copied
  --sf-admin-sys SYSTEM
                      the cloud admin system `tdd admin snow --sys` runs the
                      account administrator's steps as -- roles, package access,
                      event table, network access approvals, caller grants,
                      teardown -- and the account the run installs in
                      (default: adminsnowflake)
  --sf-package NAME   the application package to install from (default: TABSDATAX)
  --sf-package-version VERSION
                      its version, USING VERSION (default: V and --td-version
                      with underscores, V2_6_0 for 2.6.0)
  --sf-package-patch N
                      its patch (default: the latest patch of that version)
  --sf-owner-warehouse NAME
                      the guide's owner warehouse: the run only grants the owner
                      role USAGE on it (default: none -- the run creates
                      TABSDATA_SM_NAME_OWN_WH, X-Small, and drops it at cleanup)
  --sf-client-ip ADDRESS
                      this machine's IPv4 address as the Postgres instance sees
                      it, let in only while the run creates the database roles,
                      then taken out (default: asked of checkip.amazonaws.com)
  --uv-index URI      the Python package index of the client install, also
                      written into tabsdata.yaml (UV_INDEX)
                      URI is a URL, or @dev for the development index
                      (https://d3mm0r95u5i3hf.cloudfront.net/simple/), @dev:NAME
                      for namespace NAME on it (.../NAME/, what tdd pypi push
                      --at NAME publishes) or @prod for the published
                      one (https://pypi.tabsdata.com/simple/); not @local,
                      since the services in Snowflake would read localhost as
                      themselves
                      (default: none -- whatever uv is already configured with)
  --td-extras EXTRAS
                      extras to install too, as tabsdata[EXTRAS]==VERSION
                      (default: none, plain tabsdata)
  --venv-type TYPE    uv, pyenv or conda (default: uv)
  --py-version VERSION
                      interpreter for the venv (default: 3.12.13 -- the exact
                      version the instance builds its own environments with)
  --xp-suites LIST    comma-separated xp suite selectors, one stage each;
                      ALL for every suite dir
                      (default: @smoke_snow -- every lane the cloud clusters'
                      smokes run; the connections each makes get their network
                      access approved as they are created, xp --post-conn snow)
  --storage-domain SYSTEM
                      the S3 system its storage comes from (default: s3); the
                      app is granted network access to its bucket and region
  --llm-domain SYSTEM
                      create a domain on that system too (anthropic or openai),
                      ask for its host's network access, and write its API key
                      into aiagent.yaml (default: no LLM)
  --expect-services LIST
                      the app's services that must be RUNNING after every start,
                      per SHOW SERVICES (default: SRV_APISERVER)
  --force, -f         a venv, instance or Snowflake role or application of this
                      name already existing is an error unless this is given:
                      then they are removed and recreated (default: fail)
  --keep              on success, leave everything as it is: instance running,
                      application, Postgres, warehouses, roles, domains, venv,
                      xp setups (xp one-shot --keep); the Postgres instance and
                      the compute pools bill until they are dropped
                      (default: no -- everything removed; a failed run always
                      leaves everything standing)
  --py-cache-clean    first purge tabsdata from the uv and pip caches (tdd
                      pycache clean), so a republished wheel of the same version
                      is not served stale (default: no -- the cache is shared,
                      and a purge breaks an install another run is making from it)
  --profile NAME      the tdk connection profile every `tdk` call and every xp
                      suite uses (tdk COMMAND --profile NAME), so this run's
                      login never replaces another shell's on the same account
                      (default: sm_NAME)
  --from-stage N|NAME
                      resume a run that failed: the stages before N (the number
                      its stage lines show, or the name) are taken as done by
                      it, and what they left is read back from its work folder,
                      <temp>/smoke-sm_NAME.run (a failed run keeps it; a fresh
                      run replaces it). Every option that shapes the setup must
                      be the earlier run's (default: from the first stage)
  --log FILE          log file (default: <temp>/smoke-sm_NAME-<start time>.log;
                      <temp> is $TMPDIR, else /tmp)
  --tdd-dir DIR       the tdd dir to source (default: $TDD_DIR, else ~/.tdd)
  --verbose           show every command's output as it happens (default: a
                      rolling window of the running command's last lines)
  --help, -h          this help

A person is needed at login-1 (and at login-2 when the session did not survive
the restart): `tdk snow login` signs in through Snowflake in a browser, and a
smoke has no other way in yet.

Needs the Snowflake CLI (snow) on the PATH, and the systems the run reads: the
cloud admin system, s3 (storage), snowflake (the warehouse and database the
connector suites' caller grants are on) and --llm-domain's.

Worker logs: the run runs test/smoke, reads its workers' logs while their job
services are there, and checks the copies the apiserver serves from the event
table once the services are gone match them line for line.
HELP
}

NAME=""                  # required; everything is sm_$NAME
TD_VERSION=""            # required
SF_USER=""               # required: --sf-user
SF_KEY=""                # required: --sf-private-key
ADMIN_SYS="adminsnowflake"
SF_PACKAGE="TABSDATAX"
SF_PACKAGE_VERSION=""    # --sf-package-version: V<td-version> unless given
SF_PACKAGE_PATCH=""      # --sf-package-patch: the latest of the version unless given
SF_OWNER_WH_OPT=""       # --sf-owner-warehouse: the run makes its own unless given
SF_CLIENT_IP=""          # --sf-client-ip: asked of checkip unless given
STORAGE_SYSTEM="s3"      # --storage-domain: the system its storage comes from
LLM_SYSTEM=""            # --llm-domain: none unless asked for
EXPECT_SERVICES="SRV_APISERVER"
VENV_TYPE="uv"
PYTHON="3.12.13"
TD_EXTRAS=""
UV_INDEX_URI=""
# The xp suite group smoke_snow: the lanes that declare it (`tdd xp list-suites`
# lists them), one stage.
SUITES="@smoke_snow"
FORCE=""                 # 1 with --force; empty otherwise
KEEP=""                  # 1 with --keep; empty otherwise (so ${KEEP:+--keep} works)
PY_CACHE_CLEAN=""        # 1 with --py-cache-clean; empty otherwise
LOG=""
PROFILE=""               # --profile: defaults to $BASE once --name is known
FROM_STAGE=""            # --from-stage: resume an earlier run from this stage
VERBOSE=0
TDD_DIR_OPT="${TDD_DIR:-$HOME/.tdd}"

while [ $# -gt 0 ]; do
    case "$1" in
        --name) NAME="$2"; shift 2 ;;
        --td-version) TD_VERSION="$2"; shift 2 ;;
        --sf-user) SF_USER="$2"; shift 2 ;;
        --sf-private-key) SF_KEY="$2"; shift 2 ;;
        --sf-admin-sys) ADMIN_SYS="$2"; shift 2 ;;
        --sf-package) SF_PACKAGE="$2"; shift 2 ;;
        --sf-package-version) SF_PACKAGE_VERSION="$2"; shift 2 ;;
        --sf-package-patch) SF_PACKAGE_PATCH="$2"; shift 2 ;;
        --sf-owner-warehouse) SF_OWNER_WH_OPT="$2"; shift 2 ;;
        --sf-client-ip) SF_CLIENT_IP="$2"; shift 2 ;;
        --storage-domain) STORAGE_SYSTEM="$2"; shift 2 ;;
        --llm-domain) LLM_SYSTEM="$2"; shift 2 ;;
        --expect-services) EXPECT_SERVICES="$2"; shift 2 ;;
        --venv-type) VENV_TYPE="$2"; shift 2 ;;
        --py-version) PYTHON="$2"; shift 2 ;;
        --td-extras) TD_EXTRAS="$2"; shift 2 ;;
        --uv-index) UV_INDEX_URI="$2"; shift 2 ;;
        --xp-suites) SUITES="$2"; shift 2 ;;
        -f | --force) FORCE=1; shift ;;
        --keep) KEEP=1; shift ;;
        --py-cache-clean) PY_CACHE_CLEAN=1; shift ;;
        --log) LOG="$2"; shift 2 ;;
        --profile) PROFILE="$2"; shift 2 ;;
        --from-stage) FROM_STAGE="$2"; shift 2 ;;
        --tdd-dir) TDD_DIR_OPT="$2"; shift 2 ;;
        --verbose) VERBOSE=1; shift ;;
        -h | --help) usage; exit 0 ;;
        *) echo "smoke-snow: unknown option: $1 (see --help)" >&2; exit 1 ;;
    esac
done
# tdd is loaded as soon as the line is read: resolving --uv-index, the checks,
# the banner and every stage go through it (tdd _smoke).
if [ ! -r "$TDD_DIR_OPT/tdd-source.sh" ]; then
    echo "smoke-snow: no tdd dir at $TDD_DIR_OPT (tdd-source.sh missing); install with cargo make install or pass --tdd-dir" >&2
    exit 1
fi
# shellcheck disable=SC1090
. "$TDD_DIR_OPT/tdd-source.sh"
# `tdd xp --post-conn snow` runs `tdd admin snow` through the tdd dir it names
export TDD_DIR="$TDD_DIR_OPT"
UV_INDEX_URI="$(common_resolve_uv_index "$UV_INDEX_URI" --no-local)" || exit 1

case "$VENV_TYPE" in uv | pyenv | conda) ;; *) echo "smoke-snow: --venv-type must be uv, pyenv or conda" >&2; exit 1 ;; esac
missing=""
for _need in $REQUIRED_OPTIONS; do
    case "$_need" in
        --name) [ -n "$NAME" ] || missing="$missing $_need" ;;
        --td-version) [ -n "$TD_VERSION" ] || missing="$missing $_need" ;;
        --sf-user) [ -n "$SF_USER" ] || missing="$missing $_need" ;;
        --sf-private-key) [ -n "$SF_KEY" ] || missing="$missing $_need" ;;
    esac
done
if [ -n "$missing" ]; then
    echo "smoke-snow: missing required option(s):$missing (see --help)" >&2
    exit 1
fi
case "$NAME" in *[!A-Za-z0-9]*) echo "smoke-snow: --name must be alphanumeric (it becomes part of domain, xp and Snowflake names)" >&2; exit 1 ;; esac
# Snowflake identifiers go into SQL as they are: only what needs no quoting
for _ident in "--sf-user:$SF_USER" "--sf-admin-sys:$ADMIN_SYS" "--sf-package:$SF_PACKAGE" \
    "--sf-package-version:$SF_PACKAGE_VERSION" "--sf-owner-warehouse:$SF_OWNER_WH_OPT"; do
    case "${_ident#*:}" in
        *[!A-Za-z0-9_]*) echo "smoke-snow: ${_ident%%:*} must be a plain Snowflake identifier (letters, digits, underscores)" >&2; exit 1 ;;
    esac
done
case "$SF_PACKAGE_PATCH" in *[!0-9]*) echo "smoke-snow: --sf-package-patch must be a number" >&2; exit 1 ;; esac
case "$SF_CLIENT_IP" in
    '') ;;
    *[!0-9.]* | *.*.*.*.* | .* | *.) echo "smoke-snow: --sf-client-ip must be an IPv4 address" >&2; exit 1 ;;
esac
case "$LLM_SYSTEM" in
    '') LLM_HOST="" ;;
    anthropic) LLM_HOST="api.anthropic.com:443" ;;
    openai) LLM_HOST="api.openai.com:443" ;;
    *) echo "smoke-snow: --llm-domain must be anthropic or openai (the host its access is asked for)" >&2; exit 1 ;;
esac
if [ ! -r "$SF_KEY" ]; then
    echo "smoke-snow: no private key at $SF_KEY (pass --sf-private-key)" >&2
    exit 1
fi
SF_KEY="$(cd "$(dirname "$SF_KEY")" && pwd)/$(basename "$SF_KEY")"
if ! command -v snow >/dev/null 2>&1; then
    echo "smoke-snow: no Snowflake CLI (snow) on the PATH" >&2
    exit 1
fi

upper() { printf '%s' "$1" | tr '[:lower:]' '[:upper:]'; }

BASE="sm_$NAME"
PROFILE="${PROFILE:-$BASE}"   # the tdk connection is this run's own, like every name it makes
NAMES_PREFIX="$BASE"     # what the failure summary tells the reader to look for
INSTANCE="$BASE"
VENV="$BASE"
STAMP="$(date +%Y%m%d-%H%M%S)"
STORAGE_DOMAIN="${BASE}__${STORAGE_SYSTEM}"
LLM_DOMAIN="${LLM_SYSTEM:+${BASE}__${LLM_SYSTEM}}"
XP_PROJECTS=""           # the xp instance/project names this run creates, for --keep and failures
SMOKE_DOMAINS=""         # domains this run creates, appended as each one is (common_tabsdata_setup_info lists them)
LOGS_PROJECT="${BASE}__logs"   # the worker-logs stage's own xp run, kept until its logs are read
LOGS_SETUP=""            # 1 once that run is attempted: the cleanup removes what of it xp records
LOG="${LOG:-$COMMON_TMP/smoke-$INSTANCE-$STAMP.log}"
LOGS_DIR="${LOG%.log}-worker-logs"   # the live and archived copies the worker-logs check compares
# Stable, so --from-stage finds what the earlier run left there: connections,
# SQL, Postgres secrets and state.sh, the values later stages read. Made once
# the checks below pass; a fresh run replaces it, a successful one removes it.
WORK="$COMMON_TMP/smoke-$INSTANCE.run"
RUN_STATE="$WORK/state.sh"
TABSDATA_SPEC="tabsdata${TD_EXTRAS:+[$TD_EXTRAS]}==$TD_VERSION"
TDK_OPTS=(-y --accept-terms y)
CONFIGS="$HOME/.tabsdata/instances/$INSTANCE/init/input/configs"
SERVER=""                # the app's endpoint, read once its apiserver runs (endpoint stage)
EXPECT_SERVICE_LIST="$(printf '%s' "$EXPECT_SERVICES" | tr ',' ' ')"

# The guide's names, <NAME> being SM_<NAME>.
SF_NAME="SM_$(upper "$NAME")"
APP="TABSDATA_$SF_NAME"
ROLE_INS="${APP}_INS"
ROLE_OWN="${APP}_OWN"
ROLE_ADM="${APP}_ADM"
ROLE_USR="${APP}_USR"
APP_WH="${APP}_WH"
OWNER_WH="${SF_OWNER_WH_OPT:-${APP}_OWN_WH}"
PG="${APP}_PG"
PG_POLICY="${APP}_PG_POLICY"
NET_DB="${APP}_NET"
PG_RULE="$NET_DB.POSTGRES.PG_INGRESS"
SF_PACKAGE_VERSION="${SF_PACKAGE_VERSION:-V$(printf '%s' "$TD_VERSION" | tr '.' '_')}"
case "$SF_PACKAGE_VERSION" in *[!A-Za-z0-9_]*) echo "smoke-snow: --td-version $TD_VERSION makes no package version; pass --sf-package-version" >&2; exit 1 ;; esac

# The run's own Snowflake CLI configuration: two connections as --sf-user, one
# per role the guide has it act in. tdkserver runs `snow -c <connection>` and
# the CLI finds the connection through SNOWFLAKE_HOME, so exporting it here is
# what reaches every tdkserver call too; the user's own config is never read or
# written. `tdd admin snow` drops SNOWFLAKE_* for its own, so it is untouched.
SF_HOME="$WORK/snowflake"
CONN_INS="${BASE}_ins"
CONN_OWN="${BASE}_own"
SECRETS="$WORK/secrets"  # owner-only: Postgres passwords, its CA, the CLI's answers that hold them
SQL_DIR="$WORK/sql"      # every SQL the run sends, kept for the log and for a teardown by hand
export SNOWFLAKE_HOME="$SF_HOME"
SF_ADMIN=(tdd admin snow --sys "$ADMIN_SYS")
SF_INS=(snow sql -c "$CONN_INS")
SF_OWN=(snow sql -c "$CONN_OWN")
# the user role: the app grants it the endpoints and MONITOR on each run's
# job service, so it is the one that sees them
SF_USR=(snow sql -c "$CONN_OWN" --role "$ROLE_USR")
# what the run created in Snowflake, as the failure report and cleanup need it
SF_MADE=""

SUITE_LIST=()
for suite in $(printf '%s' "$SUITES" | tr ',' ' '); do SUITE_LIST[${#SUITE_LIST[@]}]="$suite"; done
if [ "${#SUITE_LIST[@]}" -eq 0 ]; then
    echo "smoke-snow: --xp-suites needs at least one selector" >&2
    exit 1
fi
# pycache is a stage whether asked for or not, so a stage keeps its number
# between a run and the one resuming it
STAGE_NAMES=(unset-td unset-pypi snowflake systems pycache)
for stage in clean-previous create-venv install domains roles owner-warehouse connections; do STAGE_NAMES[${#STAGE_NAMES[@]}]="$stage"; done
for stage in pg-network pg-instance pg-access pg-roles pg-network-trim; do STAGE_NAMES[${#STAGE_NAMES[@]}]="$stage"; done
for stage in package-access install-app instance-warehouse event-table app-roles callers request-access approve-access; do STAGE_NAMES[${#STAGE_NAMES[@]}]="$stage"; done
for stage in init configure assess create start-1 services-1 endpoint login-1 stop-1 start-2 services-2 login-2; do STAGE_NAMES[${#STAGE_NAMES[@]}]="$stage"; done
for suite in "${SUITE_LIST[@]}"; do STAGE_NAMES[${#STAGE_NAMES[@]}]="xp-$(printf '%s' "$suite" | tr '/@' '__')"; done
STAGE_NAMES[${#STAGE_NAMES[@]}]="worker-logs"
STAGE_NAMES[${#STAGE_NAMES[@]}]="cleanup"

# shellcheck disable=SC1091
. "$HERE/_common.sh"

# sf_exists KIND NAME -- Snowflake holds a KIND (roles, applications) named NAME
# exactly, asked as the account administrator. LIKE takes `_` as a wildcard, so
# the name is matched again, as it is, on the answer.
sf_exists() {
    local found
    found="$("${SF_ADMIN[@]}" sql --format JSON -q "show $1 like '$2'" 2>/dev/null |
        tdd _smoke snow-value --field name --where "name=$2" 2>/dev/null)"
    [ -n "$found" ]
}

# The crypto key and the account administrator, before anything is built: every
# system read and every Snowflake step needs them, and the existence check
# below would take a query that could not run for "nothing there". The key is
# never fetched here: a run that pops 1Password dialogs halfway is worse than
# one that says what to set.
if [ -z "${_TDD_CRYPTO_KEY:-}" ]; then
    echo "smoke-snow: _TDD_CRYPTO_KEY is not set: run tdd env set --crypto (or export it) first" >&2
    exit 1
fi
if ! ADMIN_STATUS="$("${SF_ADMIN[@]}" --status 2>&1)"; then
    echo "smoke-snow: the cloud admin system $ADMIN_SYS does not answer (tdd admin snow --sys $ADMIN_SYS --status):" >&2
    printf '%s\n' "$ADMIN_STATUS" >&2
    echo "smoke-snow: create it from tdd env set --secrets --vault @admin, or pass --sf-admin-sys" >&2
    exit 1
fi
# pg-roles runs only after the Postgres instance is made and billing: what it
# needs is asked for now
if ! PG_CHECK="$(tdd _smoke pg-check 2>&1)"; then
    echo "smoke-snow: tdd _smoke pg-roles cannot run here:" >&2
    printf '%s\n' "$PG_CHECK" >&2
    exit 1
fi

# What this run would create must not already exist -- someone's setup could be
# behind those names. --force says they are ours to replace; --from-stage that
# they are the earlier run's, which this one goes on with.
if [ -z "$FORCE" ] && [ -z "$FROM_STAGE" ]; then
    EXISTING=""
    for d in "$TDD_DIR_OPT"/managed-venvs/*/"$VENV"; do
        [ -e "$d" ] && EXISTING="$EXISTING venv:$d"
    done
    [ -e "$HOME/.tabsdata/instances/$INSTANCE" ] && EXISTING="$EXISTING instance:$HOME/.tabsdata/instances/$INSTANCE"
    sf_exists roles "$ROLE_INS" && EXISTING="$EXISTING role:$ROLE_INS"
    sf_exists applications "$APP" && EXISTING="$EXISTING application:$APP"
    if [ -n "$EXISTING" ]; then
        echo "smoke-snow: already exists:$EXISTING" >&2
        echo "smoke-snow: pass --force to delete and recreate them, or pick another --name" >&2
        exit 1
    fi
fi

# sf_keep VAR... -- VARs into state.sh as they are now, for a run resuming
# later (--from-stage); sourced, the last value of each wins. Never a secret:
# those stay in owner-only files, and domain values are read again.
sf_keep() {
    local var
    for var in "$@"; do
        printf '%s=%q\n' "$var" "${!var}" >>"$RUN_STATE"
    done
}

# sf_made WHAT -- one more kind of object this run made in Snowflake, once
# however often a resumed run repeats the stage
sf_made() {
    case " $SF_MADE " in *" $1 "*) return 0 ;; esac
    SF_MADE="$SF_MADE $1"
    sf_keep SF_MADE
}

# The options that shape the setup: a resumed run must have the earlier run's,
# or the stages it takes as done would not be the ones it needs.
RUN_OPTIONS="$TD_VERSION|$TD_EXTRAS|$SF_USER|$SF_KEY|$ADMIN_SYS|$SF_PACKAGE|$SF_PACKAGE_VERSION|$SF_PACKAGE_PATCH|$SF_OWNER_WH_OPT|$SF_CLIENT_IP|$STORAGE_SYSTEM|$LLM_SYSTEM|$VENV_TYPE|$PYTHON|$UV_INDEX_URI|$PROFILE"
if [ -n "$FROM_STAGE" ]; then
    if [ ! -r "$RUN_STATE" ]; then
        echo "smoke-snow: --from-stage: no earlier run of $INSTANCE to resume (no $RUN_STATE)" >&2
        exit 1
    fi
    RUN_OPTIONS_WAS=""
    # shellcheck disable=SC1090
    . "$RUN_STATE"
    if [ "$RUN_OPTIONS_WAS" != "$RUN_OPTIONS" ]; then
        echo "smoke-snow: --from-stage: the options that shape the setup differ from the earlier run's" >&2
        echo "smoke-snow:   was: $RUN_OPTIONS_WAS" >&2
        echo "smoke-snow:   now: $RUN_OPTIONS" >&2
        echo "smoke-snow:   (--td-version|--td-extras|--sf-user|--sf-private-key|--sf-admin-sys|--sf-package|--sf-package-version|--sf-package-patch|--sf-owner-warehouse|--sf-client-ip|--storage-domain|--llm-domain|--venv-type|--py-version|--uv-index|--profile)" >&2
        exit 1
    fi
else
    rm -rf "$WORK"
    mkdir -m 700 "$WORK"
    RUN_OPTIONS_WAS="$RUN_OPTIONS"
    sf_keep RUN_OPTIONS_WAS
fi
mkdir -p "$SF_HOME" "$SECRETS" "$SQL_DIR"
chmod 700 "$SF_HOME" "$SECRETS"

common_init "$LOG" "$VERBOSE"

# sf_file NAME [WRITER] -- the SQL WRITER prints (else stdin) into
# $SQL_DIR/NAME.sql (SF_FILE), echoed into the log: the stage line shows the
# file, the log what it said. A file it cannot write fails the stage, and
# SF_FILE is cleared first, so a failure can never send the previous file again.
# A WRITER is a function, never a `<( ... )`: bash 3.2 (macOS /bin/bash) parses
# the body of one only when it runs, and refuses an apostrophe in a comment
# there -- which `bash -n` does not see.
sf_file() {
    local file="$SQL_DIR/$1.sql"
    SF_FILE=""
    if [ $# -gt 1 ]; then "$2" >"$file"; else cat >"$file"; fi ||
        common_stage_failed "could not write $file"
    echo "--- $file"
    cat "$file"
    SF_FILE="$file"
}

# The domains' values, into THIS shell and never echoed: the configs and the
# network access read them. Read again by a resumed run, never kept.
sf_domain_values() {
    common_note "eval \$(tdd domain info --domain $STORAGE_DOMAIN --format export --prefix STORD; tdd system info --sys $STORAGE_SYSTEM --format export --prefix STORS)"
    eval "$(tdd domain info --domain "$STORAGE_DOMAIN" --format export --prefix STORD 2>/dev/null)"
    eval "$(tdd system info --sys "$STORAGE_SYSTEM" --format export --prefix STORS 2>/dev/null)"
    # S3 only: the network access the app asks for names the bucket's and the
    # region's hosts, and the storage options are AWS's
    case "${STORD__URI:-}" in
        s3://?*) ;;
        *) common_stage_failed "$STORAGE_DOMAIN is not an S3 domain (URI ${STORD__URI:-unset}): the Snowflake smoke stores in S3" ;;
    esac
    STORAGE_BUCKET="${STORD__URI#s3://}"
    STORAGE_BUCKET="${STORAGE_BUCKET%%/*}"
    common_run test -n "${STORS__REGION:-}"
    if [ -n "$LLM_SYSTEM" ]; then
        common_note "eval \$(tdd domain info --domain $LLM_DOMAIN --format export --prefix LLM)   (the key is not shown)"
        eval "$(tdd domain info --domain "$LLM_DOMAIN" --format export --prefix LLM 2>/dev/null)"
        common_run test -n "${LLM__API_KEY:+set}"
    fi
}

# sf_secret_out FILE CMD... -- CMD's answer into FILE, owner-only and never into
# the log: what holds a password (CREATE POSTGRES INSTANCE, RESET ACCESS).
sf_secret_out() {
    local file="$1"
    shift
    (umask 077 && "$@" >"$file")
}

# The teardown, written before anything is made, so a failed run can be
# undone by hand from what it names: the installer's part, then the
# administrator's. Every statement holds IF EXISTS.
sf_teardown_files() {
    sf_file teardown-1-installer <<SQL
DROP APPLICATION IF EXISTS $APP CASCADE;
DROP WAREHOUSE IF EXISTS $APP_WH;
DROP POSTGRES INSTANCE IF EXISTS $PG;
DROP NETWORK POLICY IF EXISTS $PG_POLICY;
DROP DATABASE IF EXISTS $NET_DB;
SQL
    # dropping the roles drops their grants: account privileges, caller
    # grants, package access, the owner warehouse, the user's
    sf_sql_teardown_2_admin() {
        [ -n "$SF_OWNER_WH_OPT" ] || echo "DROP WAREHOUSE IF EXISTS $OWNER_WH;"
        for role in "$ROLE_ADM" "$ROLE_USR" "$ROLE_OWN" "$ROLE_INS"; do
            echo "DROP ROLE IF EXISTS $role;"
        done
    }
    sf_file teardown-2-admin sf_sql_teardown_2_admin
}

sf_teardown_hint() {
    "$1" "snowflake  SNOWFLAKE_HOME=$SF_HOME snow sql -c $CONN_INS -f $SQL_DIR/teardown-1-installer.sql"
    "$1" "           tdd admin snow --sys $ADMIN_SYS sql -f $SQL_DIR/teardown-2-admin.sql"
    "$1" "           the Postgres instance $PG bills until it is dropped; a running instance's compute pools too"
}

# the generic failure block plus what Snowflake holds
common_on_stage_failed() {
    common_screen ""
    common_screen "$(basename "$0"): left for you to look at"
    common_tabsdata_setup_info common_indented
    if [ -n "$SF_MADE" ]; then
        common_indented "snowflake  made by this run:$SF_MADE"
        sf_teardown_hint common_indented
        common_indented "secrets    $SECRETS (Postgres passwords, its CA; owner-only)"
    fi
    common_indented "resume     the same command with --from-stage $CURRENT (stage $((STAGE_I + 1))), once its cause is fixed"
}

# The account and the user the run's connections use, from the admin system:
# one account, so the administrator and the user act on the same one.
sf_account() {
    eval "$(tdd system info --sys "$ADMIN_SYS" --key ACCOUNT --format export --prefix SFA 2>/dev/null)"
    [ -n "${SFA__ACCOUNT:-}" ] || {
        echo "the system $ADMIN_SYS holds no ACCOUNT"
        return 1
    }
    echo "account: $SFA__ACCOUNT"
}

# sf_connection NAME ROLE [WAREHOUSE] -- a key-pair connection as --sf-user into
# the run's SNOWFLAKE_HOME.
sf_connection() {
    snow connection add --connection-name "$1" --account "$SFA__ACCOUNT" --user "$SF_USER" \
        --role "$2" ${3:+--warehouse "$3"} --authenticator SNOWFLAKE_JWT \
        --private-key "$SF_KEY" --no-interactive
}

# The ranges Snowflake's Postgres instances are reached from, and this machine.
sf_egress() {
    local answer
    answer="$("${SF_INS[@]}" --format JSON -q 'SELECT SYSTEM$GET_SNOWFLAKE_EGRESS_IP_RANGES()')" || return 1
    SF_EGRESS="$(printf '%s\n' "$answer" | tdd _smoke snow-cidrs)" || return 1
    [ -n "$SF_EGRESS" ] || {
        echo "no egress range in the answer"
        return 1
    }
    echo "Snowflake egress ranges: $SF_EGRESS"
}

sf_client_ip() {
    if [ -z "$SF_CLIENT_IP" ]; then
        SF_CLIENT_IP="$(curl -fsS --max-time 20 https://checkip.amazonaws.com | tr -d '[:space:]')" || return 1
    fi
    case "$SF_CLIENT_IP" in
        '' | *[!0-9.]*) echo "no IPv4 address for this machine: '$SF_CLIENT_IP'"; return 1 ;;
    esac
    echo "this machine: $SF_CLIENT_IP"
}

# sf_value_list CIDR... -- a network rule's VALUE_LIST: ('a', 'b')
sf_value_list() {
    local list="" cidr
    for cidr in "$@"; do list="${list:+$list, }'$cidr'"; done
    printf '(%s)' "$list"
}

# Postgres instance: READY, its host and its CA.
sf_pg_ready() {
    local state
    state="$("${SF_INS[@]}" --format JSON -q "SHOW POSTGRES INSTANCES LIKE '$PG'" |
        tdd _smoke snow-value --field state --where "name=$PG")" || return 1
    echo "$PG: ${state:-not listed}"
    [ "$state" = READY ]
}

sf_pg_describe() {
    sf_secret_out "$SECRETS/pg-describe.json" "${SF_INS[@]}" --format JSON -q "DESCRIBE POSTGRES INSTANCE $PG" || return 1
    PG_HOST="$(tdd _smoke snow-property --name host <"$SECRETS/pg-describe.json")" || return 1
    tdd _smoke snow-property --name certificate --to "$SECRETS/pg-ca.pem" <"$SECRETS/pg-describe.json" || return 1
    echo "host: $PG_HOST; CA: $SECRETS/pg-ca.pem"
}

# The package version's patch: the one given, else its latest.
sf_patch() {
    [ -z "$SF_PACKAGE_PATCH" ] || {
        echo "patch $SF_PACKAGE_PATCH (--sf-package-patch)"
        return 0
    }
    SF_PACKAGE_PATCH="$("${SF_ADMIN[@]}" sql --format JSON -q "SHOW VERSIONS IN APPLICATION PACKAGE $SF_PACKAGE" |
        tdd _smoke snow-max --field patch --where "version=$SF_PACKAGE_VERSION")" || return 1
    [ -n "$SF_PACKAGE_PATCH" ] || {
        echo "the package $SF_PACKAGE has no version $SF_PACKAGE_VERSION"
        return 1
    }
    echo "$SF_PACKAGE $SF_PACKAGE_VERSION: latest patch $SF_PACKAGE_PATCH"
}

# What Snowflake granted the app at install, from the manifest: AUTO_GRANTS is
# `ready` when all five privileges are there with no grantor.
sf_auto_grants() {
    AUTO_GRANTS="$("${SF_INS[@]}" --format JSON -q "SHOW GRANTS TO APPLICATION $APP" | tdd _smoke snow-auto-grants)" || return 1
    echo "the manifest's privileges granted at install: $AUTO_GRANTS"
}

# sf_approve SPEC -- approve the latest sequence of an app's specification
# when it is pending; fails when there is none yet, for common_run_retry.
sf_approve() {
    local found
    found="$("${SF_ADMIN[@]}" sql --format JSON -q "SHOW SPECIFICATIONS IN APPLICATION $APP" |
        tdd _smoke snow-latest --spec "$1")" || return 1
    case "$found" in
        '') echo "$1: not asked for yet"; return 1 ;;
        *" APPROVED") echo "$1: approved at sequence ${found% *}"; return 0 ;;
        *" PENDING")
            "${SF_ADMIN[@]}" sql -q "ALTER APPLICATION $APP APPROVE SPECIFICATION $1 SEQUENCE_NUMBER = ${found% *}" || return 1
            echo "$1: approved sequence ${found% *}"
            ;;
        *) echo "$1: $found, only a pending one is approved"; return 1 ;;
    esac
}

# sf_services running|stopped -- every expected service of the app is RUNNING,
# or none is. tdkserver's status reads the same, but its listing is the
# provider's own; Snowflake's answer is the one this run can read for sure.
sf_services() {
    local listing service state bad=""
    "${TDK_STATUS[@]}" || true
    listing="$("${SF_OWN[@]}" --format JSON -q "SHOW SERVICES IN SCHEMA $APP.SERVICES")" || return 1
    for service in $EXPECT_SERVICE_LIST; do
        state="$(printf '%s\n' "$listing" | tdd _smoke snow-value --field status --where "name=$service")" || return 1
        echo "$service: ${state:-not listed}"
        case "$1" in
            running) [ "$state" = RUNNING ] || bad="$bad $service" ;;
            stopped) [ "$state" != RUNNING ] || bad="$bad $service" ;;
        esac
    done
    [ -z "$bad" ] || {
        echo "not $1:$bad"
        return 1
    }
}

# The apiserver's public endpoint, once Snowflake has provisioned it.
sf_endpoint() {
    local url
    url="$("${SF_USR[@]}" --format JSON -q "SHOW ENDPOINTS IN SERVICE $APP.SERVICES.SRV_APISERVER" |
        tdd _smoke snow-value --field ingress_url --where is_public=true)" || return 1
    case "$url" in
        *.snowflakecomputing.app*) ;;
        *) echo "endpoint not ready: ${url:-none listed}"; return 1 ;;
    esac
    case "$url" in https://*) SERVER="$url" ;; *) SERVER="https://$url" ;; esac
    echo "server: $SERVER"
}

# The job services of the app's runs as `kubectl get pods --output json`: what
# the worker-log check lists (common_worker_logs_live_from and _pods_gone_from).
snow_worker_pods() {
    "${SF_USR[@]}" --format JSON -q "SHOW SERVICES IN SCHEMA $APP.FUNCTIONS" | tdd _smoke snow-pods
}

TDK_STATUS=(tdd tdkserver status --instance "$INSTANCE" --accept-terms y)

common_screen "smoke-snow: effective options"
common_screen "  --name                $NAME   -> instance and venv $BASE, domains ${BASE}__<what>; Snowflake <NAME> $SF_NAME"
common_screen "  --td-version          $TD_VERSION"
common_screen "  --td-extras     ${TD_EXTRAS:-none}   -> installs $TABSDATA_SPEC"
common_screen "  --sf-user             $SF_USER   -> connections $CONN_INS ($ROLE_INS), $CONN_OWN ($ROLE_OWN) in $SF_HOME"
common_screen "  --sf-private-key      $SF_KEY"
common_screen "  --sf-admin-sys        $ADMIN_SYS   -> tdd admin snow --sys $ADMIN_SYS"
common_screen "  --sf-package          $SF_PACKAGE $SF_PACKAGE_VERSION, patch ${SF_PACKAGE_PATCH:-latest}   -> application $APP"
common_screen "  --sf-owner-warehouse  $OWNER_WH$([ -n "$SF_OWNER_WH_OPT" ] && echo "   (given: usage only)" || echo "   (made by the run)")"
common_screen "  --sf-client-ip        ${SF_CLIENT_IP:-(asked of checkip.amazonaws.com)}"
common_screen "  --venv-type           $VENV_TYPE"
common_screen "  --py-version      $PYTHON"
common_screen "  --uv-index            $(common_display "${UV_INDEX_URI:-(none)}")"
common_screen "  --xp-suites              $SUITES   -> xp suite runs ${BASE}__xp_<ts>_<suite>, projects ${BASE}_<lane>_<n>, --post-conn snow"
common_screen "  --storage-domain      $STORAGE_SYSTEM   -> domain $STORAGE_DOMAIN"
common_screen "  --llm-domain          ${LLM_SYSTEM:-(none)}${LLM_SYSTEM:+   -> domain $LLM_DOMAIN}"
common_screen "  --expect-services     $EXPECT_SERVICES"
common_screen "  --force               $([ -n "$FORCE" ] && echo "yes (replace an existing venv/instance/role/application)" || echo "no (an existing one is an error)")"
common_screen "  --keep                $([ -n "$KEEP" ] && echo "yes (also: xp one-shot --keep)" || echo "no (everything removed at the end)")"
common_screen "  --py-cache-clean      $([ -n "$PY_CACHE_CLEAN" ] && echo "yes (tabsdata purged from the uv and pip caches)" || echo "no (the caches are left alone)")"
common_screen "  --profile             $PROFILE   -> tdk COMMAND --profile $PROFILE, xp --profile $PROFILE"
common_screen "  --log                 $LOG"
common_screen "  --tdd-dir             $TDD_DIR_OPT"
common_screen "  --verbose             $([ "$VERBOSE" = 1 ] && echo yes || echo "no (rolling window of $WINDOW log lines)")"
common_screen "  login                 tdk snow login in a browser, at login-1 (and login-2 if the session did not survive the restart)"
common_screen "  worker logs           test/smoke as $LOGS_PROJECT, read live, then back from the event table once its job services are gone, and compared"
common_xp_expand_all
if [ -n "$FROM_STAGE" ]; then
    common_from_stage "$FROM_STAGE" || exit 1
    common_screen "  --from-stage          $FROM_STAGE   -> stage $COMMON_FROM on; the earlier stages read back from $WORK"
fi

# a stage before --from-stage runs its `else`: what it left in the shell, back
if common_stage unset-td "unset every TD_* variable (tdd env unset --td spares the crypto key)"; then
    common_run tdd env unset --td
else
    common_run tdd env unset --td
fi

if common_stage unset-pypi "unset the Python package index variables"; then
    common_run tdd env unset --py-idx --py-default-idx
else
    common_run tdd env unset --py-idx --py-default-idx
fi

if common_stage snowflake "the account administrator answers, and the run's own Snowflake CLI connections"; then
    # checked before the first stage (the admin system answered, the crypto key is
    # set); what it answered goes into the log
    common_note "tdd admin snow --sys $ADMIN_SYS --status: $ADMIN_STATUS"
    common_run_shown "tdd system info --sys $ADMIN_SYS --key ACCOUNT" sf_account
    sf_keep SFA__ACCOUNT
    common_run sf_connection "$CONN_INS" "$ROLE_INS"
    common_run sf_connection "$CONN_OWN" "$ROLE_OWN" "$OWNER_WH"
    common_run snow connection list
    common_run sf_teardown_files
fi

if common_stage systems "fs, $STORAGE_SYSTEM, snowflake (and --llm) plus every system the suites need must be in the tdd store"; then
    # checked UPFRONT: a run missing one must fail before anything is built
    common_run tdd system create --type dev --sys dev --force
    # fs needs an explicit absolute root: its default is target/backends/<name>
    # against the CWD, which once landed inside a checkout.
    common_run tdd system create --type fs --sys fs --sys-path "$TDD_DIR_OPT/data/fs-root" --force
    for suite in "${SUITE_LIST[@]}"; do
        common_run tdd xp list-systems --suite "$suite"
    done
    common_run tdd system status --sys "$STORAGE_SYSTEM"
    common_run tdd system status --sys snowflake
    [ -z "$LLM_SYSTEM" ] || common_run tdd system status --sys "$LLM_SYSTEM"
fi

if common_stage pycache "purge tabsdata from the uv and pip caches (--py-cache-clean)"; then
    # a republished wheel of the same version must not be served stale from the
    # cache; opt-in, since the cache is shared and a purge breaks an install
    # another run is making from it
    if [ -z "$PY_CACHE_CLEAN" ]; then
        common_stage_skip "no --py-cache-clean: the caches are left alone"
    else
        common_run tdd pycache clean
    fi
fi

if common_stage clean-previous "remove what a previous $INSTANCE left (--force; nothing exists otherwise)"; then
    # scoped to THIS run's names: the instance, then the installer's objects --
    # while its role still exists to drop them -- then the roles
    if [ -d "$HOME/.tabsdata/instances/$INSTANCE" ]; then
        common_note "a previous instance folder exists; best-effort delete, then remove it"
        tdd tdkserver delete --instance "$INSTANCE" "${TDK_OPTS[@]}" || true
        common_run rm -rf "$HOME/.tabsdata/instances/$INSTANCE"
    fi
    if [ -n "$FORCE" ] && sf_exists roles "$ROLE_INS"; then
        common_run "${SF_INS[@]}" -f "$SQL_DIR/teardown-1-installer.sql"
    fi
    if [ -n "$FORCE" ] && { sf_exists roles "$ROLE_INS" || sf_exists roles "$ROLE_OWN"; }; then
        common_run "${SF_ADMIN[@]}" sql -f "$SQL_DIR/teardown-2-admin.sql"
    fi
fi

if common_stage create-venv "leave any active venv, then create and activate the managed venv $VENV ($VENV_TYPE, python $PYTHON)"; then
    # Whatever this shell was in has to go first: `tdd venv create` refuses under a
    # venv tdd did not activate, and the one a developer is most likely to be
    # standing in -- their project's own -- is exactly that. --force is what leaves
    # one tdd did not enter, and says "no venv was active" rather than failing when
    # the shell is already clean.
    common_run tdd venv deactivate --force
    # shellcheck disable=SC2086
    common_run tdd venv create --name "$VENV" --type "$VENV_TYPE" --python "$PYTHON" ${FORCE:+--force}
else
    common_run tdd venv deactivate --force
    common_run tdd venv activate --name "$VENV"
fi

if common_stage install "uv pip install $TABSDATA_SPEC into $VENV"; then
    # tabsdata 2.6.0 pins grpcio-tools==1.82.0, which PyPI yanked; uv resolves a
    # yanked release only when it is pinned directly, so for that version the pin
    # goes on the line beside tabsdata -- and the run says so.
    INSTALL_PINS=()
    [ "$TD_VERSION" = "2.6.0" ] && INSTALL_PINS=("grpcio-tools==1.82.0")
    # shellcheck disable=SC2086
    common_run uv pip install ${UV_INDEX_URI:+--index "$UV_INDEX_URI" --index-strategy unsafe-best-match} "$TABSDATA_SPEC" "${INSTALL_PINS[@]}"
    for program in tdkserver tdk; do
        common_run test -x "$(dirname "$(command -v python)")/$program"
    done
    [ "${#INSTALL_PINS[@]}" -eq 0 ] || common_remark "workaround: tabsdata 2.6.0 pins grpcio-tools==1.82.0, yanked on PyPI, which uv refuses unless pinned directly; it was pinned on the install line"
fi

if common_stage domains "domains $STORAGE_DOMAIN${LLM_SYSTEM:+, $LLM_DOMAIN} -- the instance's storage${LLM_SYSTEM:+ and LLM key}"; then
    # Each domain is this run's slice of the shared system. Values are eval'd into
    # THIS shell, never echoed; they fill the config files below.
    common_run tdd domain create --sys "$STORAGE_SYSTEM" --domain "$STORAGE_DOMAIN" --force
    SMOKE_DOMAINS="$SMOKE_DOMAINS $STORAGE_DOMAIN"
    if [ -n "$LLM_SYSTEM" ]; then
        common_run tdd domain create --sys "$LLM_SYSTEM" --domain "$LLM_DOMAIN" --force
        SMOKE_DOMAINS="$SMOKE_DOMAINS $LLM_DOMAIN"
    fi
    sf_keep SMOKE_DOMAINS
    sf_domain_values
else
    sf_domain_values
fi

if common_stage roles "the four roles, the installer's account privileges, all granted to $SF_USER (guide: Create the Roles)"; then
    sf_sql_roles() {
        for role in "$ROLE_INS" "$ROLE_OWN" "$ROLE_ADM" "$ROLE_USR"; do
            echo "CREATE ROLE IF NOT EXISTS $role;"
        done
        echo "GRANT ROLE $ROLE_USR TO ROLE $ROLE_ADM;"
        for privilege in "CREATE APPLICATION" "CREATE DATABASE" "CREATE WAREHOUSE" "CREATE POSTGRES INSTANCE" "CREATE NETWORK POLICY"; do
            echo "GRANT $privilege ON ACCOUNT TO ROLE $ROLE_INS;"
        done
        # Not the manifest's five (CREATE COMPUTE POOL, ...): Snowflake grants
        # them to the app at install (manifest_version 2), which install-app
        # checks, so the installer needs none of them.
        for role in "$ROLE_INS" "$ROLE_OWN" "$ROLE_ADM" "$ROLE_USR"; do
            echo "GRANT ROLE $role TO USER $SF_USER;"
        done
    }
    sf_file 01-roles sf_sql_roles
    sf_made roles
    common_run "${SF_ADMIN[@]}" sql -f "$SF_FILE"
fi

if common_stage owner-warehouse "USAGE on $OWNER_WH for $ROLE_OWN (guide: Choose a Warehouse for the Owner)"; then
    sf_sql_owner_warehouse() {
        if [ -z "$SF_OWNER_WH_OPT" ]; then
            echo "CREATE WAREHOUSE IF NOT EXISTS $OWNER_WH WAREHOUSE_SIZE = XSMALL INITIALLY_SUSPENDED = TRUE AUTO_RESUME = TRUE AUTO_SUSPEND = 60;"
        fi
        echo "GRANT USAGE ON WAREHOUSE $OWNER_WH TO ROLE $ROLE_OWN;"
    }
    sf_file 02-owner-warehouse sf_sql_owner_warehouse
    [ -n "$SF_OWNER_WH_OPT" ] || sf_made owner-warehouse
    common_run "${SF_ADMIN[@]}" sql -f "$SF_FILE"
fi

if common_stage connections "the installer's and the owner's connections reach Snowflake (guide: Connect the Snowflake CLI)"; then
    common_run snow connection test --connection "$CONN_INS"
    common_run snow connection test --connection "$CONN_OWN"
fi

if common_stage pg-network "the Postgres network rule and policy: Snowflake's egress ranges and this machine (guide: Create the Postgres Database, 1)"; then
    common_run_shown "snow sql -c $CONN_INS -q 'SELECT SYSTEM\$GET_SNOWFLAKE_EGRESS_IP_RANGES()'" sf_egress
    common_run_shown "curl https://checkip.amazonaws.com (unless --sf-client-ip)" sf_client_ip
    sf_keep SF_EGRESS SF_CLIENT_IP
    # shellcheck disable=SC2086
    sf_file 03-pg-network <<SQL
CREATE DATABASE IF NOT EXISTS $NET_DB;
CREATE SCHEMA IF NOT EXISTS $NET_DB.POSTGRES;
CREATE NETWORK RULE $PG_RULE TYPE = IPV4 MODE = POSTGRES_INGRESS VALUE_LIST = $(sf_value_list $SF_EGRESS "$SF_CLIENT_IP/32");
CREATE NETWORK POLICY $PG_POLICY ALLOWED_NETWORK_RULE_LIST = ('$PG_RULE');
SQL
    sf_made network-policy
    common_run "${SF_INS[@]}" -f "$SF_FILE"
fi

if common_stage pg-instance "create the Postgres instance $PG, wait for READY, read its host and CA (guide: Create the Postgres Database, 2)"; then
    sf_file 04-pg-instance <<SQL
CREATE POSTGRES INSTANCE $PG
  COMPUTE_FAMILY = 'BURST_M'
  STORAGE_SIZE_GB = 10
  AUTHENTICATION_AUTHORITY = POSTGRES
  POSTGRES_VERSION = 18
  NETWORK_POLICY = '$PG_POLICY'
  POSTGRES_SETTINGS = '{"postgres:max_locks_per_transaction": "1024"}';
SQL
    sf_made postgres
    # the answer holds the passwords of snowflake_admin and application: a file
    # only the run reads, never the log
    common_run_shown "snow sql -c $CONN_INS -f $SF_FILE > $SECRETS/pg-create.json" \
        sf_secret_out "$SECRETS/pg-create.json" "${SF_INS[@]}" --format JSON -f "$SF_FILE"
    common_run_retry 60 20 sf_pg_ready
    common_run_shown "snow sql -c $CONN_INS -q 'DESCRIBE POSTGRES INSTANCE $PG' > $SECRETS/pg-describe.json" sf_pg_describe
    sf_keep PG_HOST
fi

if common_stage pg-access "snowflake_admin's password, reset (guide: Create the Postgres Database, 3)"; then
    sf_file 05-pg-access <<SQL
ALTER POSTGRES INSTANCE $PG RESET ACCESS FOR 'snowflake_admin';
SQL
    common_run_shown "snow sql -c $CONN_INS -f $SF_FILE > $SECRETS/pg-access.json" \
        sf_secret_out "$SECRETS/pg-access.json" "${SF_INS[@]}" --format JSON -f "$SF_FILE"
    common_run_shown "tdd _smoke snow-password --to $SECRETS/pg-admin.password < $SECRETS/pg-access.json" \
        tdd _smoke snow-password --to "$SECRETS/pg-admin.password" <"$SECRETS/pg-access.json"
fi

if common_stage pg-roles "the roles tabsdata and td_across_projects, and the database tabsdata (guide: Create the Postgres Database, 4 and 5)"; then
    common_run tdd _smoke pg-roles --host "$PG_HOST" --ca "$SECRETS/pg-ca.pem" \
        --admin-password-file "$SECRETS/pg-admin.password" --password-file "$SECRETS/pg-tabsdata.password"
fi

if common_stage pg-network-trim "the Postgres rule back to Snowflake's ranges only (guide: remove your machine's access)"; then
    # shellcheck disable=SC2086
    sf_file 06-pg-network-trim <<SQL
ALTER NETWORK RULE $PG_RULE SET VALUE_LIST = $(sf_value_list $SF_EGRESS);
SQL
    common_run "${SF_INS[@]}" -f "$SF_FILE"
fi

if common_stage package-access "INSTALL and DEVELOP on $SF_PACKAGE for $ROLE_INS, standing in for a listing"; then
    common_run_shown "tdd admin snow sql -q 'SHOW VERSIONS IN APPLICATION PACKAGE $SF_PACKAGE' (the patch)" sf_patch
    sf_keep SF_PACKAGE_PATCH
    sf_file 07-package-access <<SQL
GRANT INSTALL, DEVELOP ON APPLICATION PACKAGE $SF_PACKAGE TO ROLE $ROLE_INS;
SQL
    common_run "${SF_ADMIN[@]}" sql -f "$SF_FILE"
fi

if common_stage install-app "create the application $APP from $SF_PACKAGE $SF_PACKAGE_VERSION, then what its install granted it (guide: Install from the Listing)"; then
    sf_file 08-install-app <<SQL
CREATE APPLICATION $APP FROM APPLICATION PACKAGE $SF_PACKAGE USING VERSION $SF_PACKAGE_VERSION PATCH $SF_PACKAGE_PATCH;
SQL
    sf_made application
    common_run "${SF_INS[@]}" -f "$SF_FILE"
    common_run "${SF_INS[@]}" -q "SHOW APPLICATIONS LIKE '$APP'"
    # Nobody grants the app its account privileges: the install alone must
    # have (guide: Grant the Privileges, a check).
    common_run_shown "snow sql -c $CONN_INS -q 'SHOW GRANTS TO APPLICATION $APP'" sf_auto_grants
    if [ "$AUTO_GRANTS" != ready ]; then
        common_stage_failed "the install did not grant the manifest's privileges (see the log)"
    fi
fi

if common_stage instance-warehouse "the warehouse $APP_WH, used by the app (guide: Create the Warehouse)"; then
    sf_file 09-instance-warehouse <<SQL
CREATE WAREHOUSE IF NOT EXISTS $APP_WH
  WAREHOUSE_SIZE = XSMALL
  INITIALLY_SUSPENDED = TRUE
  AUTO_RESUME = TRUE
  AUTO_SUSPEND = 60
  ENABLE_QUERY_ACCELERATION = FALSE
  STATEMENT_TIMEOUT_IN_SECONDS = 300;
GRANT USAGE ON WAREHOUSE $APP_WH TO APPLICATION $APP;
SQL
    common_run "${SF_INS[@]}" -f "$SF_FILE"
fi

if common_stage event-table "the app reads the event table, where its archived worker logs are (guide: Grant Access to the Event Table)"; then
    sf_file 10-event-table <<SQL
GRANT APPLICATION ROLE SNOWFLAKE.EVENTS_VIEWER TO APPLICATION $APP;
SQL
    common_run "${SF_ADMIN[@]}" sql -f "$SF_FILE"
fi

if common_stage app-roles "the app's roles OWN and USR to $ROLE_OWN and $ROLE_USR (guide: Grant the Application Roles)"; then
    sf_file 11-app-roles <<SQL
GRANT APPLICATION ROLE $APP.OWN TO ROLE $ROLE_OWN;
GRANT APPLICATION ROLE $APP.USR TO ROLE $ROLE_USR;
SQL
    common_run "${SF_INS[@]}" -f "$SF_FILE"
fi

if common_stage callers "the caller grants the Snowflake connector suites need, on the snowflake system's warehouse and database (guide: Network Access for Connectors)"; then
    common_note "eval \$(tdd system info --sys snowflake --key WAREHOUSE|DATABASE --format export --prefix SFC)"
    eval "$(tdd system info --sys snowflake --key WAREHOUSE --format export --prefix SFC 2>/dev/null)"
    eval "$(tdd system info --sys snowflake --key DATABASE --format export --prefix SFC 2>/dev/null)"
    common_run test -n "${SFC__WAREHOUSE:+set}" -a -n "${SFC__DATABASE:+set}"
    # Also to the installer role: Snowflake refuses a caller grant to an app in
    # development mode whose owner lacks it (snowplow `callers`).
    sf_sql_callers() {
        for grantee in "APPLICATION $APP" "ROLE $ROLE_INS"; do
            cat <<SQL
GRANT CALLER USAGE ON WAREHOUSE $SFC__WAREHOUSE TO $grantee;
GRANT ALL CALLER PRIVILEGES ON DATABASE $SFC__DATABASE TO $grantee;
GRANT CALLER OBJECT MANAGEMENT ON DATABASE $SFC__DATABASE TO $grantee;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL SCHEMAS IN DATABASE $SFC__DATABASE TO $grantee;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL TABLES IN DATABASE $SFC__DATABASE TO $grantee;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL STAGES IN DATABASE $SFC__DATABASE TO $grantee;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL FILE FORMATS IN DATABASE $SFC__DATABASE TO $grantee;
GRANT CALLER FULL MANAGEMENT ON ACCOUNT TO $grantee;
SQL
        done
    }
    sf_file 12-callers sf_sql_callers
    common_run "${SF_ADMIN[@]}" sql -f "$SF_FILE"
fi

if common_stage request-access "the owner asks for the database, storage${LLM_SYSTEM:+ and LLM} hosts (guide: Approve the Network Access)"; then
    sf_sql_request_access() {
        echo "CALL $APP.API.REQUEST_ACCESS('database_access', '[\"$PG_HOST:5432\"]');"
        echo "CALL $APP.API.REQUEST_ACCESS('storage_access', '[\"$STORAGE_BUCKET.s3.$STORS__REGION.amazonaws.com:443\", \"s3.$STORS__REGION.amazonaws.com:443\"]');"
        [ -z "$LLM_HOST" ] || echo "CALL $APP.API.REQUEST_ACCESS('llm_agents_access', '[\"$LLM_HOST\"]');"
    }
    sf_file 13-request-access sf_sql_request_access
    common_run "${SF_OWN[@]}" -f "$SF_FILE"
fi

if common_stage approve-access "the account administrator approves each request (guide: Approve the Network Access)"; then
    SPECS="TD_DATABASE TD_STORAGE${LLM_HOST:+ TD_LLM_AGENTS}"
    for spec in $SPECS; do
        common_run_retry 12 5 sf_approve "$spec"
    done
    common_run "${SF_OWN[@]}" -q "CALL $APP.API.LIST_ACCESSES()"
fi

if common_stage init "tdkserver init --provider snowapp --instance $INSTANCE (the editable config folder)"; then
    common_run tdd tdkserver init --instance "$INSTANCE" --provider snowapp --connection "$CONN_OWN" \
        --application "$APP" "${TDK_OPTS[@]}"
    common_run test -d "$CONFIGS"
fi

if common_stage configure "fill the config files: database, storage, warehouse and roles, LLM key, uv index (guide: Configure Tabsdata)"; then
    # The configs as init wrote them, before any fill, for placeholders-left:
    # tdkserver takes a named value supplied in one file for every file holding the
    # same placeholder, so the check needs to see what each file started with.
    common_run cp -R "$CONFIGS" "$WORK/configs.init"
    # Values travel in the environment, never on a command line.
    common_note "database: \${{literal:tdk_database_*}}, \${{secret:postgres_system_*}} and the CA of $PG"
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{literal:tdk_database_host}}' "$PG_HOST"
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{literal:tdk_database_port}}' 5432
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{literal:tdk_database_name}}' tabsdata
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{secret:postgres_system_user}}' tabsdata
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{secret:postgres_system_password}}' "$(cat "$SECRETS/pg-tabsdata.password")"
    common_fill_pem "$CONFIGS"/*.yaml -- '${{secret:tdk_database_ssl_root_cert_pem}}' "$(cat "$SECRETS/pg-ca.pem")"
    common_note "storage: the ROOT/BUNDLES/IMAGES mounts under ${STORD__URI%/}/ with the $STORAGE_SYSTEM system's credentials"
    common_run tdd _smoke fill-storage --file "$CONFIGS/apiserver.storage.yaml" --cloud aws --add-options
    common_note "warehouse and roles: $APP_WH, $ROLE_USR, $ROLE_ADM"
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{literal:snowapp_query_warehouse}}' "$APP_WH"
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{literal:snowapp_authenticator_user_role}}' "$ROLE_USR"
    common_fill_placeholder "$CONFIGS"/*.yaml -- '${{literal:snowapp_authenticator_admin_role}}' "$ROLE_ADM"
    if [ -n "$LLM_SYSTEM" ]; then
        common_note "aiagent: the $LLM_SYSTEM key from $LLM_DOMAIN"
        common_fill_placeholder "$CONFIGS/aiagent.yaml" -- "\${{secret:$LLM_SYSTEM-key?}}" "$LLM__API_KEY"
    fi
    if [ -n "$UV_INDEX_URI" ]; then
        common_note "tabsdata.yaml: UV_INDEX -> $(common_display "$UV_INDEX_URI")"
        common_run tdd _smoke set-uv-index --file "$CONFIGS/tabsdata.yaml" --uri "$UV_INDEX_URI"
    fi
    common_run tdd _smoke placeholders-left --dir "$CONFIGS" --init-dir "$WORK/configs.init"
    common_run tdd tdkserver config check --instance "$INSTANCE" --init --accept-terms y
fi

if common_stage assess "tdkserver assess: the instance can be created (guide: Assess the Instance)"; then
    common_run tdd tdkserver assess --instance "$INSTANCE" --explain --accept-terms y
fi

if common_stage create "tdkserver create (upload the config), then delete the plaintext input folder (guide: Create Instance, Post-Installation Cleanup)"; then
    sf_made instance
    common_run tdd tdkserver create --instance "$INSTANCE" "${TDK_OPTS[@]}"
    # the input folder holds the secrets in plain text; create uploaded them
    common_run rm -rf "$HOME/.tabsdata/instances/$INSTANCE/init"
fi

if common_stage start-1 "tdkserver start (the first start builds environments and runs the db setup)"; then
    common_run tdd tdkserver start --instance "$INSTANCE" "${TDK_OPTS[@]}"
fi

if common_stage services-1 "every expected service is RUNNING: $EXPECT_SERVICES"; then
    common_run_retry 30 10 sf_services running
fi

if common_stage endpoint "the apiserver's public endpoint, once Snowflake provisioned it"; then
    common_run_retry 30 10 sf_endpoint
    sf_keep SERVER
fi

if common_stage login-1 "tdk snow login on the endpoint (profile $PROFILE): sign in to Snowflake as $SF_USER in the browser"; then
    common_note "a browser opens on Snowflake's sign-in; if it does not, the URL is in the window below"
    common_run tdd tdk snow login --profile "$PROFILE" --server "$SERVER" --account "$SFA__ACCOUNT"
    common_run tdd tdk status --profile "$PROFILE" --format json
fi

if common_stage stop-1 "tdkserver stop"; then
    common_run tdd tdkserver stop --instance "$INSTANCE" "${TDK_OPTS[@]}"
    common_run_retry 30 10 sf_services stopped
fi

if common_stage start-2 "tdkserver start"; then
    common_run tdd tdkserver start --instance "$INSTANCE" "${TDK_OPTS[@]}"
fi

if common_stage services-2 "every expected service is RUNNING: $EXPECT_SERVICES"; then
    common_run_retry 30 10 sf_services running
fi

if common_stage login-2 "the session survived the restart, or tdk snow login again (profile $PROFILE)"; then
    if tdd tdk status --profile "$PROFILE" --format json; then
        common_remark "the Snowflake session survived the restart: no second sign-in"
    else
        common_note "the session did not survive the restart: a browser opens on Snowflake's sign-in again"
        common_run tdd tdk snow login --profile "$PROFILE" --server "$SERVER" --account "$SFA__ACCOUNT"
    fi
fi

# what `tdd xp --post-conn snow` approves the connections' network access on
export TDD_SNOW_APP="$APP"
export TDD_SNOW_SYS="$ADMIN_SYS"
for suite in "${SUITE_LIST[@]}"; do
    run="${BASE}__xp_$(date -u +%Y%m%dT%H%M%S)_$(printf '%s' "$suite" | tr -c 'A-Za-z0-9\n' '_')"
    if common_stage --continue "xp-$(printf '%s' "$suite" | tr '/@' '__')" "xp one-shot $suite as $run, each connection's network access approved (continue on error)"; then
        XP_PROJECTS="$XP_PROJECTS $run"
        sf_keep XP_PROJECTS
        # shellcheck disable=SC2086
        common_run tdd xp one-shot --suite "$suite" --suite-run "$run" --name "$BASE" --profile "$PROFILE" --post-conn snow ${KEEP:+--keep}
    fi
done

if common_stage --continue worker-logs "run test/smoke as $LOGS_PROJECT, read its workers' live logs, then their copies from the event table once their job services are gone, line for line (continue on error)"; then
XP_PROJECTS="$XP_PROJECTS $LOGS_PROJECT"
sf_keep XP_PROJECTS
# the run's name is fixed, so one an earlier smoke left (a failed --keep
# one-shot; its server is gone) goes first: xp would reuse it, or refuse it.
# The archive lags the run by a few minutes, hence the long wait at the end.
common_run tdd xp destroy-instance --suite-run "$LOGS_PROJECT" &&
    LOGS_SETUP=1 &&
    sf_keep LOGS_SETUP &&
    common_run tdd xp one-shot --suite test/smoke --suite-run "$LOGS_PROJECT" --project "$LOGS_PROJECT" --profile "$PROFILE" --post-conn snow --keep &&
    common_run_retry 5 3 common_worker_logs_live_from "$PROFILE" "$LOGS_PROJECT" "$LOGS_DIR" -- snow_worker_pods &&
    common_run_retry 30 10 common_worker_pods_gone_from "$PROFILE" "$LOGS_PROJECT" -- snow_worker_pods &&
    common_run_retry 36 20 common_worker_logs_archived "$PROFILE" "$LOGS_PROJECT" snowflake "$LOGS_DIR"
fi

if [ -n "$KEEP" ]; then
    common_stage cleanup "keeping the whole setup as it is (--keep)"
    common_note "use it: export SNOWFLAKE_HOME=$SF_HOME _TDD_VENV=$VENV; tdd tdk status --profile $PROFILE --format json"
    common_tabsdata_setup_info common_note
    sf_teardown_hint common_note
    common_note "the run's work folder, its connections and secrets: $WORK"
    common_finish
fi
common_stage cleanup "destroy the domains, delete the instance, uninstall the app, drop what Snowflake holds of the run, delete the venv"
# xp (no --keep) destroyed its own domains; ours go youngest first
[ -z "$LLM_DOMAIN" ] || common_run tdd domain destroy --domain "$LLM_DOMAIN" --force
common_run tdd domain destroy --domain "$STORAGE_DOMAIN" --force
# the worker-logs run was kept to read its logs: its domains and suite run
# are ours too, if the one-shot got as far as recording the run
if [ -n "$LOGS_SETUP" ] && common_xp_run_exists "$LOGS_PROJECT"; then
    common_run tdd xp destroy-domains --suite-run "$LOGS_PROJECT"
    common_run tdd xp destroy-instance --suite-run "$LOGS_PROJECT"
fi
common_run tdd tdkserver stop --instance "$INSTANCE" "${TDK_OPTS[@]}"
common_run tdd tdkserver delete --instance "$INSTANCE" "${TDK_OPTS[@]}"
common_run rm -rf "$HOME/.tabsdata/instances/$INSTANCE"
common_run tdd tdk logout --profile "$PROFILE" --format json
# the app first (its compute pools and integrations go with it), then what the
# installer made, then the roles -- which takes every grant with them
common_run "${SF_INS[@]}" -f "$SQL_DIR/teardown-1-installer.sql"
common_run "${SF_ADMIN[@]}" sql -f "$SQL_DIR/teardown-2-admin.sql"
common_run tdd venv deactivate
common_run tdd venv delete --name "$VENV"
rm -rf "$WORK"
common_finish
