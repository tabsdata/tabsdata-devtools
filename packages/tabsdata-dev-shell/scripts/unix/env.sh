#
# Copyright 2026 Tabsdata Inc.
#

# shellcheck disable=SC1090
. "${_TDD_COMMON_SH:?tdd: common.sh not loaded; source tdd-source.sh}"

# Setting and unsetting variables in the caller's shell is the one thing a
# Python tool cannot do, so this one command owns every variable tdd manages:
#
#     crypto     _TDD_CRYPTO_KEY            from 1Password, via `tdd _1p fetch --crypto`,
#                                          or verbatim from --value
#     secrets    <PREFIX>__<KEY>..., _TDD_SYSTEMS   via `tdd _1p fetch --secrets`; the latter lists
#                                                  the prefixes, which is how unset knows what to remove
#     pypi-uv-publish UV_PUBLISH_USERNAME, UV_PUBLISH_PASSWORD    the PyPI upload credentials, via `tdd _1p fetch
#                                                  --pypi-uv-publish` (DevSecrets' PYPI_USERNAME/_PASSWORD)
#     td         TD_*                              (unset only)
#     vars       <PREFIX>*                         (unset only)
#     sys/domain <NAME>__<KEY>...                  a system's or domain's descriptor, via `tdd system|domain
#                                                  info --format export --prefix NAME`, NAME uppercased
#     anthropic/openai  ANTHROPIC__API_KEY, OPENAI__API_KEY  the API key of an anthropic / openai system (named
#                                                  after its type unless given), via `tdd system info
#                                                  --format export --prefix TYPE --key API_KEY`
#     py-idx     UV_INDEX, PIP_EXTRA_INDEX_URL     the extra Python package index, with UV_INDEX_STRATEGY=
#                                                  unsafe-best-match so uv considers it (+ legacy UV_EXTRA_INDEX_URL on unset)
#     py-default-idx  UV_DEFAULT_INDEX, PIP_INDEX_URL  the default index (+ legacy UV_INDEX_URL on unset)
#
# `set` exports, `unset` removes, `show` lists them all (`-` marks unset) in
# three sorted groups: TD (everything starting with TD that is set, the two
# above always), PyPi (the index variables and uv publish's credentials), Secrets.

tdd_fn_register env "set, unset or show this shell's crypto key, 1Password secrets, TD_ and Python index variables"

# Built-in option defaults: what `tdd env config` writes as its template,
# and what `--show` compares against.
tdd_defaults_env() {
    printf '%s\n' "set|--vault|crypto, pypi-uv-publish: $_TDD_VAULT_CRYPTO; secrets: $_TDD_VAULT_SECRETS" \
        "set|--item|DevSecrets" "set|--field|TD_BACKENDS_CRYPTO_KEY" "set|--value|" "set|--force|false" \
        "show|--group|all" "show|--reveal|false"
}

_TDD_VARS_CRYPTO="_TDD_CRYPTO_KEY"
# Where --crypto and --secrets read from unless --vault says otherwise, as
# provider refs. Literals, not $ONE_PASSWORD_*: a vault is a choice made on the
# command line, and a variable in the environment silently changing which vault
# a key comes from is exactly the kind of surprise these commands are meant to
# remove. The minimum key length is crypto.MIN_SECRET_LEN, checked by a test.
_TDD_VAULT_CRYPTO="1p:Employee"
_TDD_VAULT_SECRETS="1p:dev_xp"
_TDD_CRYPTO_MIN=12
_TDD_VARS_SYSTEMS="_TDD_SYSTEMS"
# What --pypi-uv-publish sets: the names uv publish reads, so `uv publish` needs
# nothing else. They come from the crypto key's vault and item, under the
# fields PYPI_USERNAME/_PASSWORD (`_1p fetch` owns that mapping).
_TDD_VARS_PYPI_UV_PUBLISH="UV_PUBLISH_USERNAME UV_PUBLISH_PASSWORD"
# What --anthropic and --openai set: one variable each, whatever the system is
# called -- the name a reader of the key looks for is the provider's, and it is
# the <TYPE>__<KEY> a `tdd system create --type anthropic` reads too.
_TDD_VARS_AI_KEY="API_KEY"
_TDD_VARS_ANTHROPIC="ANTHROPIC__$_TDD_VARS_AI_KEY"
_TDD_VARS_OPENAI="OPENAI__$_TDD_VARS_AI_KEY"
_TDD_VARS_PY_EXTRA="UV_INDEX PIP_EXTRA_INDEX_URL"
_TDD_VARS_PY_EXTRA_LEGACY="UV_EXTRA_INDEX_URL"
# An extra index only matters if uv may pick a package from it over the
# default one; the default strategy never does.
_TDD_VARS_PY_STRATEGY="UV_INDEX_STRATEGY"
_TDD_VARS_PY_STRATEGY_VALUE="unsafe-best-match"
_TDD_VARS_PY_DEFAULT="UV_DEFAULT_INDEX PIP_INDEX_URL"
_TDD_VARS_PY_DEFAULT_LEGACY="UV_INDEX_URL"

tddfn_env() {
    _tdd_cmd_reset
    case "${1:-}" in
        config)
            shift
            _TDD_CMD="env-config"
            _tdd_config_action env "$@"
            _tdd_rc=$?
            ;;
        tdd-source)
            shift
            _TDD_CMD="env-tdd-source"
            _tdd_vars_tdd_source "$@"
            _tdd_rc=$?
            ;;
        set | unset | show)
            _tdd_sub="$1"
            shift
            _TDD_CMD="env-$_tdd_sub"
            "_tdd_vars_$_tdd_sub" "$@"
            _tdd_rc=$?
            ;;
        --help | -h)
            _tdd_vars_help
            _tdd_rc=0
            ;;
        "")
            _tdd_error "a subcommand is required: set, unset or show (see --help)"
            _tdd_rc=1
            ;;
        *)
            _tdd_error "unknown subcommand: $1 (see --help)"
            _tdd_rc=1
            ;;
    esac
    unset _tdd_sub _tdd_all _tdd_sys _tdd_domain _tdd_anthropic _tdd_openai _TDD_VARS_PREFIX _tdd_crypto _tdd_secrets _tdd_pypi_uv_publish _tdd_td _tdd_prefixes _tdd_py_extra _tdd_py_default _tdd_vault _tdd_item _tdd_field _tdd_value _tdd_reveal _tdd_rest _TDD_INDEX_RESOLVED \
        _tdd_force _tdd_kept _tdd_args _tdd_lines _tdd_err _tdd_names _tdd_n _tdd_json _tdd_v _tdd_p _tdd_rows _tdd_set_names _tdd_unset_names _tdd_row _tdd_val _tdd_shown
    return "$_tdd_rc"
}

_tdd_vars_help() {
    _tdd_help_text <<'HELP'
usage: tdd env [-h] [-v] [--format {json,view}] SUBCOMMAND ...

set, unset or show the variables tdd manages in this shell: the descriptor crypto key, the
1Password secrets, tabsdata's TD_ settings and the Python index variables

positional arguments:
  SUBCOMMAND
    set  export the selected variables, in this shell
    unset  remove the selected variables
    show  every variable these commands handle, set or not
    tdd-source  load $TDD_DIR/tdd-source.sh again, in this shell
    config  this command's config file: --show, --default, --create [--force]

example: tdd env set --crypto --secrets && tdd env show
HELP
}

_tdd_vars_help_set() {
    _tdd_help_text <<'HELP'
usage: tdd env set (--crypto | --secrets | --pypi-uv-publish | --sys NAME | --domain NAME | --anthropic [SYS] | --openai [SYS] | --py-idx URL | --py-default-idx URL)...
                   [--vault 1p:VAULT] [--item ITEM] [--field FIELD] [--value VALUE] [--force]

Export the selected variables in THIS shell; several selections combine in one call. The
crypto key, the secrets and the PyPI upload credentials come from 1Password, through one
`tdd _1p fetch` whose export lines are eval'd here, so nothing is written to disk. The vault
defaults are literals: no variable of the environment decides which vault a key comes from.

options:
  --crypto  _TDD_CRYPTO_KEY, the key that encrypts the system and domain descriptors; read only when the variable is not already set, unless --force (or --value, which reads nothing)
  --secrets  every <PREFIX>__<KEY> secret of a shared vault, plus _TDD_SYSTEMS, the prefix list that `unset --secrets` reads back
  --pypi-uv-publish  the PyPI upload credentials, for uv publish: the fields PYPI_USERNAME and PYPI_PASSWORD of item DevSecrets (the crypto key's item and vault) exported as UV_PUBLISH_USERNAME and UV_PUBLISH_PASSWORD, the names `uv publish` reads. Fetched every time, set or not
  --sys NAME  system NAME's descriptor as <NAME>__<KEY> variables, NAME uppercased: what `tdd system info --sys NAME --format export --prefix NAME` prints (repeatable; needs _TDD_CRYPTO_KEY, which --crypto in the same call sets first)
  --domain NAME  domain NAME's descriptor the same way, from `tdd domain info --domain NAME` (repeatable)
  --anthropic [SYS]  ANTHROPIC__API_KEY, the API key of system SYS (default: anthropic, the type's own name), from `tdd system info --sys SYS --format export --prefix ANTHROPIC --key API_KEY`. The variable is named after the provider whatever SYS is called. When _TDD_CRYPTO_KEY is not set it is fetched first, as --crypto would
  --openai [SYS]  OPENAI__API_KEY the same way, from system SYS (default: openai)
  --py-idx URL  the extra Python package index: UV_INDEX and PIP_EXTRA_INDEX_URL, plus UV_INDEX_STRATEGY=unsafe-best-match so uv considers it. URL is a URL, or @dev for the development index (https://d3mm0r95u5i3hf.cloudfront.net/simple/), @dev:NAME for namespace NAME on it (https://d3mm0r95u5i3hf.cloudfront.net/NAME/, what tdd pypi push --at NAME publishes), @local[::PORT][:NAME] for tdd pypi serve on this machine (http://localhost:PORT/NAME/, PORT 8000 and NAME simple unless given) or @prod for the published one (https://pypi.tabsdata.com/simple/)
  --py-default-idx URL  the default Python package index: UV_DEFAULT_INDEX and PIP_INDEX_URL. Takes @dev, @dev:NAME, @local[::PORT][:NAME] and @prod too
  --vault 1p:VAULT  the vault to read from, as a provider ref (1p is the only provider today), or an alias: @dev (1p:dev_xp) or @admin (1p:dev_admin_cloud, the cloud admin systems' items). Defaults: --crypto and --pypi-uv-publish 1p:Employee, --secrets 1p:dev_xp
  --item ITEM  --crypto: the item in the vault (default: DevSecrets)
  --field FIELD  --crypto: the field of that item (default: TD_BACKENDS_CRYPTO_KEY)
  --value VALUE  --crypto: this value IS the key (at least 12 characters); nothing is read from 1Password and the variable is replaced whether or not it is set. Not with --vault, --item or --field
  --force, -f  --crypto: fetch from 1Password even if _TDD_CRYPTO_KEY is already set
HELP
}

_tdd_vars_help_unset() {
    _tdd_help_text <<'HELP'
usage: tdd env unset (--all | --crypto | --secrets | --pypi-uv-publish | --td | --vars PREFIX | --sys NAME | --domain NAME | --anthropic | --openai | --py-idx | --py-default-idx)...

Remove the selected variables from THIS shell; several selections combine in one call.

options:
  --all  every selection below that takes no value -- not --vars, --sys or --domain: --crypto --secrets --pypi-uv-publish --td --anthropic --openai --py-idx --py-default-idx
  --crypto  _TDD_CRYPTO_KEY
  --secrets  every secret _TDD_SYSTEMS names, and the list itself
  --pypi-uv-publish  UV_PUBLISH_USERNAME and UV_PUBLISH_PASSWORD
  --td  every variable starting with TD_ -- tabsdata's own. tdd's _TDD_SYSTEMS and _TDD_CRYPTO_KEY are not among them; --secrets and --crypto remove those
  --vars PREFIX  every variable starting with PREFIX (repeatable). TDD_DIR, the tdd dir itself, is never unset
  --sys NAME  every <NAME>__<KEY> variable, NAME uppercased: what `set --sys NAME` exported, without reading the descriptor, which may be gone (repeatable)
  --domain NAME  the same for a domain (repeatable)
  --anthropic  ANTHROPIC__API_KEY
  --openai  OPENAI__API_KEY
  --py-idx  UV_INDEX and PIP_EXTRA_INDEX_URL, and the legacy UV_EXTRA_INDEX_URL with them
  --py-default-idx  UV_DEFAULT_INDEX and PIP_INDEX_URL, and the legacy UV_INDEX_URL with them
HELP
}

_tdd_vars_help_tdd_source() {
    _tdd_help_text <<'HELP'
usage: tdd env tdd-source

Load $TDD_DIR/tdd-source.sh again, in this shell. That file is generated by tdd-install, so a
reinstall does not reach a shell that sourced the old one -- every other shell file is linked
to the checkout and needs nothing. Use it after `cargo make dev` to get the new `tdd` function
without opening a new terminal.
HELP
}

_tdd_vars_help_show() {
    _tdd_help_text <<'HELP'
usage: tdd env show [--group {all,td,pypi,secrets}] [--reveal]

Every variable these commands handle, NAME=value when set and -NAME when not, in three sorted
groups: TD (every variable starting with TD, plus _TDD_CRYPTO_KEY, and _TDD_SYSTEMS while it
is set), PyPi (the index variables and UV_PUBLISH_USERNAME/UV_PUBLISH_PASSWORD) and Secrets (what
_TDD_SYSTEMS names, plus ANTHROPIC__API_KEY and OPENAI__API_KEY while set). A value
whose name says PASSWORD, SECRET, TOKEN, KEY, PASS, _PAT, _PEM or PEM_ is masked in every
group -- a certificate is both a credential and unreadable in a listing.

options:
  --group {all,td,pypi,secrets}  print one group instead of all three (default: all)
  --reveal  print the masked values instead of masking them
HELP
}

# Names of the exported variables matching an extended regex, one per line.
# From lines that look like assignments -- a value holding a newline must not
# be mistaken for a variable.
_tdd_vars_names() {
    env | awk -F= '/^[A-Za-z_][A-Za-z0-9_]*=/{print $1}' | grep -E "$1" | sort
}

# Run `tdd-exe TOOL ACTION ARGS` -- `_1p fetch`, `system info`, `domain info` --
# and eval its export lines here -- the one way a value a Python tool read
# reaches this shell; appends the names it set to _tdd_set_names. Returns 1
# after reporting.
_tdd_vars_apply() {
    _tdd_err="$(mktemp)"
    _tdd_lines="$(tdd-exe "$@" 2>"$_tdd_err")"
    if [ $? -ne 0 ]; then
        _tdd_error "tdd $1 $2 failed: $(grep -v '^details:' "$_tdd_err" | tail -1)" "$(cat "$_tdd_err")"
        rm -f "$_tdd_err"
        return 1
    fi
    rm -f "$_tdd_err"
    if [ -z "$_tdd_lines" ]; then
        _tdd_error "tdd $1 $2 returned nothing to export"
        return 1
    fi
    eval "$_tdd_lines"
    _tdd_set_names="$_tdd_set_names $(printf '%s\n' "$_tdd_lines" | sed -n 's/^export \([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' | tr '\n' ' ')"
    return 0
}

# The variable prefix for a system or domain NAME: NAME uppercased, into
# _TDD_VARS_PREFIX. Descriptor names are letters, digits and _ already; one
# that starts with a digit cannot start a variable name, and ALL (or a comma
# list) is info's batch form, which renders each backend under its own name.
# tr with the letters spelled out, not [:lower:]: no locale decides them.
# Returns 1 after reporting.
_tdd_vars_prefix() {
    case "$2" in
        "" | ALL | [0-9]* | *[!A-Za-z0-9_]*)
            _tdd_error "$1 takes one name of letters, digits and _, not starting with a digit (got: $2)"
            return 1 ;;
    esac
    _TDD_VARS_PREFIX="$(printf '%s' "$2" | tr 'abcdefghijklmnopqrstuvwxyz' 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')"
}

# `--anthropic [SYS]` / `--openai [SYS]`: the value is optional, so only an
# argument that is not an option is one -- `--anthropic --crypto` names no
# system. Sets _TDD_OPTVAL (the default, $1, when none is given) and
# _TDD_CONSUMED. $1 the default, the rest the remaining arguments.
_tdd_vars_optsys() {
    case "$2" in
        *=*) _TDD_OPTVAL="${2#*=}"; _TDD_CONSUMED=1 ;;
        *)
            case "${3:-}" in
                "" | -*) _TDD_OPTVAL="$1"; _TDD_CONSUMED=1 ;;
                *) _TDD_OPTVAL="$3"; _TDD_CONSUMED=2 ;;
            esac ;;
    esac
}

# `tdd system info --sys NAME --format export --prefix TYPE --key API_KEY`,
# applied: one variable, <TYPE>__API_KEY. OPTION NAME TYPE-uppercased.
_tdd_vars_apply_ai() {
    _tdd_info "tdd system info --sys $2 --format export --prefix $3 --key $_TDD_VARS_AI_KEY"
    _tdd_vars_apply system info --sys "$2" --format export --prefix "$3" --key "$_TDD_VARS_AI_KEY"
}

# Every --sys and --domain NAME checked before anything runs -- after the
# options are read, so an error honours --format json however late it came.
_tdd_vars_check_names() {
    for _tdd_v in $(printf '%s' "$_tdd_sys"); do _tdd_vars_prefix --sys "$_tdd_v" || return 1; done
    for _tdd_v in $(printf '%s' "$_tdd_domain"); do _tdd_vars_prefix --domain "$_tdd_v" || return 1; done
    [ -z "${_tdd_anthropic:-}" ] || _tdd_vars_prefix --anthropic "$_tdd_anthropic" || return 1
    [ -z "${_tdd_openai:-}" ] || _tdd_vars_prefix --openai "$_tdd_openai" || return 1
}

# `tdd system|domain info --sys|--domain NAME --format export --prefix PREFIX`,
# applied: KIND OPTION NAME.
_tdd_vars_apply_descriptor() {
    _tdd_vars_prefix "$2" "$3" || return 1
    _tdd_info "tdd $1 info $2 $3 --format export --prefix $_TDD_VARS_PREFIX"
    _tdd_vars_apply "$1" info "$2" "$3" --format export --prefix "$_TDD_VARS_PREFIX"
}

_tdd_vars_set() {
    _tdd_sys=""
    _tdd_domain=""
    _tdd_anthropic=""
    _tdd_openai=""
    _tdd_crypto=0
    _tdd_secrets=0
    _tdd_pypi_uv_publish=0
    _tdd_py_extra=""
    _tdd_py_default=""
    _tdd_vault=""
    _tdd_item=""
    _tdd_field=""
    _tdd_value=""
    _tdd_force=0
    _tdd_set_names=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --crypto) _tdd_crypto=1; shift ;;
            --secrets) _tdd_secrets=1; shift ;;
            --pypi-uv-publish) _tdd_pypi_uv_publish=1; shift ;;
            --sys | --sys=*)
                _tdd_optval "$@" || { _tdd_error "--sys needs a NAME"; return 1; }
                _tdd_sys="$_tdd_sys $_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --domain | --domain=*)
                _tdd_optval "$@" || { _tdd_error "--domain needs a NAME"; return 1; }
                _tdd_domain="$_tdd_domain $_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --anthropic | --anthropic=*)
                _tdd_vars_optsys anthropic "$@"
                [ -n "$_TDD_OPTVAL" ] || { _tdd_error "--anthropic= needs a system name"; return 1; }
                _tdd_anthropic="$_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --openai | --openai=*)
                _tdd_vars_optsys openai "$@"
                [ -n "$_TDD_OPTVAL" ] || { _tdd_error "--openai= needs a system name"; return 1; }
                _tdd_openai="$_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --force | -f) _tdd_force=1; shift ;;
            --vault | --vault=*)
                _tdd_optval "$@" || { _tdd_error "--vault needs a value"; return 1; }
                _tdd_vault="$_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --item | --item=*)
                _tdd_optval "$@" || { _tdd_error "--item needs a value"; return 1; }
                _tdd_item="$_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --field | --field=*)
                _tdd_optval "$@" || { _tdd_error "--field needs a value"; return 1; }
                _tdd_field="$_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --value | --value=*)
                _tdd_optval "$@" || { _tdd_error "--value needs a value"; return 1; }
                _tdd_value="$_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --py-idx | --py-idx=*)
                _tdd_optval "$@" || { _tdd_error "--py-idx needs a URL"; return 1; }
                _tdd_resolve_index "$_TDD_OPTVAL" \
                    || { _tdd_error "unknown --py-idx marker: $_TDD_OPTVAL (@dev, @dev:NAME, @local[::PORT][:NAME], @prod, or a URL)"; return 1; }
                # An empty value is refused here rather than falling through to
                # "nothing selected", which names the wrong problem.
                [ -n "$_TDD_INDEX_RESOLVED" ] || { _tdd_error "--py-idx needs a URL"; return 1; }
                _tdd_py_extra="$_TDD_INDEX_RESOLVED"; shift "$_TDD_CONSUMED" ;;
            --py-default-idx | --py-default-idx=*)
                _tdd_optval "$@" || { _tdd_error "--py-default-idx needs a URL"; return 1; }
                _tdd_resolve_index "$_TDD_OPTVAL" \
                    || { _tdd_error "unknown --py-default-idx marker: $_TDD_OPTVAL (@dev, @dev:NAME, @local[::PORT][:NAME], @prod, or a URL)"; return 1; }
                # An empty value is refused here rather than falling through to
                # "nothing selected", which names the wrong problem.
                [ -n "$_TDD_INDEX_RESOLVED" ] || { _tdd_error "--py-default-idx needs a URL"; return 1; }
                _tdd_py_default="$_TDD_INDEX_RESOLVED"; shift "$_TDD_CONSUMED" ;;
            *)
                _tdd_common_opt "$@" || { _tdd_error "unknown option: $1 (see --help)"; return 1; }
                shift "$_TDD_CONSUMED" ;;
        esac
    done
    if [ "$_TDD_HELP" = 1 ]; then
        _tdd_vars_help_set
        return 0
    fi
    _tdd_cmd_check || return 1
    _tdd_vars_check_names || return 1
    if [ -n "$_tdd_value" ] && [ "$_tdd_crypto" = 0 ]; then
        # Before "nothing selected": --value says what to set, not that anything is.
        _tdd_error "--value is the crypto key itself; pass --crypto to say so"
        return 1
    fi
    if [ "$_tdd_crypto" = 0 ] && [ "$_tdd_secrets" = 0 ] && [ "$_tdd_pypi_uv_publish" = 0 ] && [ -z "$_tdd_sys$_tdd_domain$_tdd_anthropic$_tdd_openai" ] && [ -z "$_tdd_py_extra" ] && [ -z "$_tdd_py_default" ]; then
        _tdd_error "nothing selected: --crypto, --secrets, --pypi-uv-publish, --sys NAME, --domain NAME, --anthropic [SYS], --openai [SYS], --py-idx URL and/or --py-default-idx URL (see --help)"
        return 1
    fi
    if [ -n "$_tdd_vault" ]; then
        # One form for both selections: a provider ref, which is what
        # `_1p fetch` takes for each (1p is the only provider), or an alias,
        # which `_1p` resolves -- it holds what each stands for.
        case "$_tdd_vault" in
            1p:?* | @dev | @admin) ;;
            *) _tdd_error "--vault takes a vault as a provider ref, 1p:NAME, or an alias, @dev or @admin (got: $_tdd_vault)"; return 1 ;;
        esac
    fi
    if [ -n "$_tdd_value" ]; then
        if [ -n "$_tdd_vault$_tdd_item$_tdd_field" ]; then
            _tdd_error "--value is the key itself; --vault, --item and --field say where to read one instead"
            return 1
        fi
        # The value never reaches an event or the failure log; only its length.
        if [ "${#_tdd_value}" -lt "$_TDD_CRYPTO_MIN" ]; then
            _tdd_error "--value must be at least $_TDD_CRYPTO_MIN characters, got ${#_tdd_value}"
            return 1
        fi
    fi
    if [ -n "$_tdd_anthropic$_tdd_openai" ] && [ "$_tdd_crypto" = 0 ] && [ -z "${_TDD_CRYPTO_KEY:-}" ]; then
        # The key sits in an encrypted descriptor, so asking for it is asking
        # for the crypto key too: fetched as --crypto would, --vault, --item and
        # --field included, rather than failing on a missing variable the
        # command itself knows how to set.
        _tdd_info "$_TDD_VARS_CRYPTO is not set; fetching it first, as --crypto would"
        _tdd_crypto=1
    fi
    _tdd_kept=""
    if [ "$_tdd_crypto" = 1 ] && [ -n "$_tdd_value" ]; then
        # Given, not fetched: no trip to 1Password, so nothing to keep or force.
        export "$_TDD_VARS_CRYPTO=$_tdd_value"
        _tdd_set_names="$_tdd_set_names $_TDD_VARS_CRYPTO"
        _tdd_crypto=0
    fi
    if [ "$_tdd_crypto" = 1 ] && [ -n "${_TDD_CRYPTO_KEY:-}" ] && [ "$_tdd_force" != 1 ]; then
        # Already there: no trip to 1Password (a signed-in `op` is not a given
        # in every shell); --force refetches.
        _tdd_kept="$_TDD_VARS_CRYPTO"
        # The ok says it when the key was the only selection; otherwise say it here.
        if [ "$_tdd_secrets" = 1 ] || [ "$_tdd_pypi_uv_publish" = 1 ] || [ -n "$_tdd_sys$_tdd_domain$_tdd_anthropic$_tdd_openai" ] || [ -n "$_tdd_py_extra" ] || [ -n "$_tdd_py_default" ]; then
            _tdd_info "$_TDD_VARS_CRYPTO is already set; not fetched (use --force to refetch)"
        fi
        _tdd_crypto=0
    fi
    # Every 1Password selection is one fetch: one child, one trip through `op` sign-in.
    _tdd_args=""
    if [ "$_tdd_crypto" = 1 ]; then
        _tdd_args=" --crypto=${_tdd_vault:-$_TDD_VAULT_CRYPTO}"
        [ -n "$_tdd_item" ] && _tdd_args="$_tdd_args --item=$_tdd_item"
        [ -n "$_tdd_field" ] && _tdd_args="$_tdd_args --field=$_tdd_field"
    fi
    if [ "$_tdd_secrets" = 1 ]; then
        _tdd_args="$_tdd_args --secrets=${_tdd_vault:-$_TDD_VAULT_SECRETS}"
    fi
    if [ "$_tdd_pypi_uv_publish" = 1 ]; then
        _tdd_args="$_tdd_args --pypi-uv-publish=${_tdd_vault:-$_TDD_VAULT_CRYPTO}"
    fi
    if [ -n "$_tdd_args" ]; then
        _tdd_info "tdd _1p fetch$_tdd_args"
        # shellcheck disable=SC2086
        _tdd_vars_apply _1p fetch $(printf '%s' "$_tdd_args") || return 1
    fi
    for _tdd_v in $(printf '%s' "$_tdd_sys"); do
        _tdd_vars_apply_descriptor system --sys "$_tdd_v" || return 1
    done
    for _tdd_v in $(printf '%s' "$_tdd_domain"); do
        _tdd_vars_apply_descriptor domain --domain "$_tdd_v" || return 1
    done
    if [ -n "$_tdd_anthropic" ]; then
        _tdd_vars_apply_ai --anthropic "$_tdd_anthropic" ANTHROPIC || return 1
    fi
    if [ -n "$_tdd_openai" ]; then
        _tdd_vars_apply_ai --openai "$_tdd_openai" OPENAI || return 1
    fi
    if [ -n "$_tdd_py_extra" ]; then
        for _tdd_v in $(printf '%s' "$_TDD_VARS_PY_EXTRA"); do
            export "$_tdd_v=$_tdd_py_extra"
            _tdd_set_names="$_tdd_set_names $_tdd_v"
        done
        export "$_TDD_VARS_PY_STRATEGY=$_TDD_VARS_PY_STRATEGY_VALUE"
        _tdd_set_names="$_tdd_set_names $_TDD_VARS_PY_STRATEGY"
    fi
    if [ -n "$_tdd_py_default" ]; then
        for _tdd_v in $(printf '%s' "$_TDD_VARS_PY_DEFAULT"); do
            export "$_tdd_v=$_tdd_py_default"
            _tdd_set_names="$_tdd_set_names $_tdd_v"
        done
    fi
    _tdd_names="$(printf '%s\n' $(printf '%s' "$_tdd_set_names") | grep -c .)"
    _tdd_json=""
    for _tdd_v in $(printf '%s' "$_tdd_set_names"); do _tdd_json="$_tdd_json${_tdd_json:+,}\"$_tdd_v\""; done
    if [ "$_tdd_names" = 0 ] && [ -n "$_tdd_kept" ]; then
        _tdd_ok "$_tdd_kept already set; nothing fetched" "\"set\":[],\"kept\":[\"$_tdd_kept\"]"
    else
        _tdd_ok "set $_tdd_names variable(s) in this shell: $(printf '%s' "$_tdd_set_names" | sed 's/^ *//; s/ *$//')${_tdd_kept:+ ($_tdd_kept already set, kept)}" "\"set\":[$_tdd_json],\"kept\":[${_tdd_kept:+\"$_tdd_kept\"}]"
    fi
}

_tdd_vars_unset() {
    _tdd_all=0
    _tdd_sys=""
    _tdd_domain=""
    _tdd_anthropic=""
    _tdd_openai=""
    _tdd_crypto=0
    _tdd_secrets=0
    _tdd_pypi_uv_publish=0
    _tdd_td=0
    _tdd_prefixes=""
    _tdd_py_extra=0
    _tdd_py_default=0
    while [ $# -gt 0 ]; do
        case "$1" in
            --all)
                _tdd_all=1 _tdd_crypto=1 _tdd_secrets=1 _tdd_pypi_uv_publish=1 _tdd_td=1 _tdd_py_extra=1 _tdd_py_default=1
                _tdd_anthropic=1 _tdd_openai=1
                shift ;;
            --crypto) _tdd_crypto=1; shift ;;
            --secrets) _tdd_secrets=1; shift ;;
            --pypi-uv-publish) _tdd_pypi_uv_publish=1; shift ;;
            --td) _tdd_td=1; shift ;;
            --sys | --sys=*)
                _tdd_optval "$@" || { _tdd_error "--sys needs a NAME"; return 1; }
                _tdd_sys="$_tdd_sys $_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --domain | --domain=*)
                _tdd_optval "$@" || { _tdd_error "--domain needs a NAME"; return 1; }
                _tdd_domain="$_tdd_domain $_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            --vars | --vars=*)
                _tdd_optval "$@" || { _tdd_error "--vars needs a PREFIX"; return 1; }
                _tdd_prefixes="$_tdd_prefixes $_TDD_OPTVAL"; shift "$_TDD_CONSUMED" ;;
            # The SYS a `set` line carries is accepted and ignored: the variable
            # is named after the provider, so there is nothing for it to say.
            --anthropic | --anthropic=*)
                _tdd_vars_optsys anthropic "$@"
                _tdd_anthropic=1; shift "$_TDD_CONSUMED" ;;
            --openai | --openai=*)
                _tdd_vars_optsys openai "$@"
                _tdd_openai=1; shift "$_TDD_CONSUMED" ;;
            --py-idx | --py-idx=*) _tdd_py_extra=1; shift ;;
            --py-default-idx | --py-default-idx=*) _tdd_py_default=1; shift ;;
            *)
                _tdd_common_opt "$@" || { _tdd_error "unknown option: $1 (see --help)"; return 1; }
                shift "$_TDD_CONSUMED" ;;
        esac
    done
    if [ "$_TDD_HELP" = 1 ]; then
        _tdd_vars_help_unset
        return 0
    fi
    _tdd_cmd_check || return 1
    for _tdd_v in $(printf '%s' "$_tdd_sys"); do _tdd_vars_prefix --sys "$_tdd_v" || return 1; done
    for _tdd_v in $(printf '%s' "$_tdd_domain"); do _tdd_vars_prefix --domain "$_tdd_v" || return 1; done
    if [ "$_tdd_crypto" = 0 ] && [ "$_tdd_secrets" = 0 ] && [ "$_tdd_pypi_uv_publish" = 0 ] && [ "$_tdd_td" = 0 ] && [ -z "$_tdd_prefixes$_tdd_sys$_tdd_domain$_tdd_anthropic$_tdd_openai" ] && [ "$_tdd_py_extra" = 0 ] && [ "$_tdd_py_default" = 0 ]; then
        _tdd_error "nothing selected: --all, --crypto, --secrets, --pypi-uv-publish, --td, --vars PREFIX, --sys NAME, --domain NAME, --anthropic, --openai, --py-idx and/or --py-default-idx (see --help)"
        return 1
    fi
    _tdd_unset_names=""
    [ "$_tdd_crypto" = 1 ] && _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_CRYPTO"
    if [ "$_tdd_secrets" = 1 ]; then
        if [ -z "${_TDD_SYSTEMS:-}" ]; then
            # --all asked for whatever is there, so no secrets is not news.
            [ "$_tdd_all" = 1 ] || _tdd_warn "$_TDD_VARS_SYSTEMS is not set: no secrets are recorded in this shell, none removed"
        else
            for _tdd_p in $(printf '%s' "$_TDD_SYSTEMS"); do
                _tdd_unset_names="$_tdd_unset_names $(_tdd_vars_names "^${_tdd_p}__" | tr '\n' ' ')"
            done
            _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_SYSTEMS"
        fi
    fi
    [ "$_tdd_pypi_uv_publish" = 1 ] && _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_PYPI_UV_PUBLISH"
    [ "$_tdd_td" = 1 ] && _tdd_unset_names="$_tdd_unset_names $(_tdd_vars_names '^TD_' | tr '\n' ' ')"
    for _tdd_p in $(printf '%s' "$_tdd_prefixes"); do
        _tdd_unset_names="$_tdd_unset_names $(_tdd_vars_names "^${_tdd_p}" | tr '\n' ' ')"
    done
    # By prefix, not by `info --format unset`: the descriptor may be gone, or
    # unreadable without the crypto key, and the variables are still here.
    for _tdd_v in $(printf '%s' "$_tdd_sys $_tdd_domain"); do
        _tdd_vars_prefix --sys "$_tdd_v"
        _tdd_unset_names="$_tdd_unset_names $(_tdd_vars_names "^${_TDD_VARS_PREFIX}__" | tr '\n' ' ')"
    done
    [ -n "$_tdd_anthropic" ] && _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_ANTHROPIC"
    [ -n "$_tdd_openai" ] && _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_OPENAI"
    [ "$_tdd_py_extra" = 1 ] && _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_PY_EXTRA $_TDD_VARS_PY_EXTRA_LEGACY $_TDD_VARS_PY_STRATEGY"
    [ "$_tdd_py_default" = 1 ] && _tdd_unset_names="$_tdd_unset_names $_TDD_VARS_PY_DEFAULT $_TDD_VARS_PY_DEFAULT_LEGACY"
    # Only what is actually set counts as unset; dedupe (--vars TD and --td overlap).
    # TDD_DIR is never unset: it is how `tdd` itself finds its dir in this shell,
    # and a prefix like --vars TD would otherwise take it out.
    _tdd_names=""
    for _tdd_v in $(printf '%s\n' $(printf '%s' "$_tdd_unset_names") | sort -u); do
        if [ "$_tdd_v" = "TDD_DIR" ]; then
            _tdd_info "TDD_DIR kept (tdd needs it; never unset)"
            continue
        fi
        if [ -n "$(eval "printf '%s' \"\${$_tdd_v+x}\"")" ]; then
            unset "$_tdd_v"
            _tdd_debug "unset $_tdd_v"
            _tdd_names="$_tdd_names $_tdd_v"
        fi
    done
    _tdd_json=""
    for _tdd_v in $(printf '%s' "$_tdd_names"); do _tdd_json="$_tdd_json${_tdd_json:+,}\"$_tdd_v\""; done
    if [ -z "$_tdd_names" ]; then
        _tdd_ok "nothing to unset" '"unset":[]'
    else
        _tdd_ok "unset $(printf '%s\n' $(printf '%s' "$_tdd_names") | grep -c .) variable(s): $(printf '%s' "$_tdd_names" | sed 's/^ *//')" "\"unset\":[$_tdd_json]"
    fi
}

# One `show` line: `NAME=value` when set, `- NAME` when not, indented under its
# group heading -- the `-` is the marker, a set variable gets spaces instead. Credentials -- the crypto key and any secret whose name says so
# (PASSWORD, SECRET, TOKEN, KEY, PASS, _PAT) -- are masked unless --reveal.
# Is this group asked for? `all` is every one of them.
_tdd_vars_wanted() {
    [ "$_tdd_group" = all ] || [ "$_tdd_group" = "$1" ]
}

# `tdd env tdd-source`: load $TDD_DIR/tdd-source.sh again, in this shell.
#
# The file is generated by tdd-install, so unlike every other shell file -- which
# an editable install links straight to the checkout -- a reinstall leaves the
# copy this shell loaded behind. Re-sourcing is what picks the new one up, and
# the whole reason it belongs to `env`: it changes this shell and nothing else
# can. It redefines the very function that is running, which shells allow: the
# invocation in flight finishes on the body it started with.
_tdd_vars_tdd_source() {
    while [ $# -gt 0 ]; do
        _tdd_common_opt "$@" || { _tdd_error "unknown option: $1 (see --help)"; return 1; }
        shift "$_TDD_CONSUMED"
    done
    if [ "$_TDD_HELP" = 1 ]; then
        _tdd_vars_help_tdd_source
        return 0
    fi
    _tdd_cmd_check || return 1
    _tdd_src="$TDD_DIR/tdd-source.sh"
    if [ ! -r "$_tdd_src" ]; then
        _tdd_error "no $_tdd_src to source; build the tdd dir first (tdd-install)"
        return 1
    fi
    _TDD_RESOURCING=1
    # shellcheck disable=SC1090
    . "$_tdd_src"
    _tdd_rc2=$?
    unset _TDD_RESOURCING
    if [ "$_tdd_rc2" != 0 ]; then
        _tdd_error "could not source $_tdd_src (status $_tdd_rc2)"
        unset _tdd_rc2
        return 1
    fi
    unset _tdd_rc2
    _tdd_ok "re-sourced $_tdd_src ($(cat "$TDD_DIR/VERSION" 2>/dev/null || echo '?'))" \
        "\"file\":\"$(_tdd_json_str "$_tdd_src")\""
}

_tdd_vars_show_row() {
    if [ -z "$(eval "printf '%s' \"\${$1+x}\"")" ]; then
        _tdd_rows="$_tdd_rows  - $1
"
        _tdd_json="$_tdd_json${_tdd_json:+,}{\"name\":\"$1\",\"group\":\"$2\",\"set\":false}"
        return 0
    fi
    _tdd_val="$(eval "printf '%s' \"\$$1\"")"
    _tdd_shown="$_tdd_val"
    if [ "$_tdd_reveal" != 1 ]; then
        # By name, in every group: TD_BACKENDS_CRYPTO_KEY is as much a secret in
        # the TD group as any <SYSTEM>__PASSWORD is among the secrets, and a
        # masked non-secret costs nothing -- --reveal prints the value.
        case "$1" in
            "$_TDD_VARS_CRYPTO" | *PASSWORD* | *SECRET* | *TOKEN* | *KEY* | *PASS* | *_PAT | *_PAT_* | *_PEM* | *PEM_*)
                # Two characters of the WHOLE value, not of every line of it.
                # This was `cut -c1-2`, which is line-oriented: a multi-line
                # secret came back as the first two characters of each of its
                # lines, so a masked certificate printed four readable lines --
                # in a listing whose only job is to mask, and into the json
                # `value` field with them. Parameter expansion instead, so
                # there is no subprocess and no tool whose idea of a line
                # matters. A value shorter than two characters has no second
                # character to strip, and is shown whole before the stars, the
                # same as the PowerShell half's Substring(0, min(2, length)).
                _tdd_rest="${_tdd_val#??}"
                if [ "$_tdd_rest" = "$_tdd_val" ]; then
                    _tdd_shown="$_tdd_val****"
                else
                    _tdd_shown="${_tdd_val%"$_tdd_rest"}****"
                fi ;;
        esac
    fi
    _tdd_rows="$_tdd_rows    $1=$_tdd_shown
"
    _tdd_json="$_tdd_json${_tdd_json:+,}{\"name\":\"$1\",\"group\":\"$2\",\"set\":true,\"value\":\"$(_tdd_json_str "$_tdd_shown")\"}"
}

# A group: its heading, then one row per name, names sorted and deduplicated.
# $1 heading, $2 group id, the rest the names (a name may repeat).
_tdd_vars_show_group() {
    _tdd_rows="$_tdd_rows$1:
"
    _tdd_p="$1"
    _tdd_v="$2"
    shift 2
    if [ $# -eq 0 ]; then
        _tdd_rows="$_tdd_rows  (none)
"
        return 0
    fi
    for _tdd_n in $(printf '%s\n' "$@" | sort -u); do
        _tdd_vars_show_row "$_tdd_n" "$_tdd_v"
    done
}

_tdd_vars_show() {
    _tdd_reveal=0
    _tdd_group=all
    while [ $# -gt 0 ]; do
        case "$1" in
            --reveal) _tdd_reveal=1; shift ;;
            --group | --group=*)
                _tdd_optval "$@" || { _tdd_error "--group needs a value"; return 1; }
                _tdd_group="$_TDD_OPTVAL"
                shift "$_TDD_CONSUMED" ;;
            *)
                _tdd_common_opt "$@" || { _tdd_error "unknown option: $1 (see --help)"; return 1; }
                shift "$_TDD_CONSUMED" ;;
        esac
    done
    if [ "$_TDD_HELP" = 1 ]; then
        _tdd_vars_help_show
        return 0
    fi
    case "$_tdd_group" in
        all | td | pypi | secrets) ;;
        *)
            _tdd_error "--group must be all, td, pypi or secrets, got $_tdd_group"
            return 1 ;;
    esac
    _tdd_cmd_check || return 1
    _tdd_rows=""
    _tdd_json=""
    # TD: everything starting with TD (TD_, TDD_, TDX_, ...) that is set, plus
    # tdd's own private ones below.
    # shellcheck disable=SC2046
    # The crypto key is named even when unset (worth a `-` row: nothing works
    # without it); _TDD_SYSTEMS is bookkeeping, listed only while secrets are loaded.
    _tdd_vars_wanted td && _tdd_vars_show_group TD td "$_TDD_VARS_CRYPTO" ${_TDD_SYSTEMS+"$_TDD_VARS_SYSTEMS"} $(_tdd_vars_names '^TD')
    # shellcheck disable=SC2046
    _tdd_vars_wanted pypi && _tdd_vars_show_group PyPi pypi $(printf '%s' "$_TDD_VARS_PY_EXTRA $_TDD_VARS_PY_EXTRA_LEGACY $_TDD_VARS_PY_STRATEGY $_TDD_VARS_PY_DEFAULT $_TDD_VARS_PY_DEFAULT_LEGACY $_TDD_VARS_PYPI_UV_PUBLISH")
    if _tdd_vars_wanted secrets; then
        _tdd_names=""
        for _tdd_p in $(printf '%s' "${_TDD_SYSTEMS:-}"); do
            _tdd_names="$_tdd_names $(_tdd_vars_names "^${_tdd_p}__" | tr '\n' ' ')"
        done
        # What --anthropic and --openai set, while set: no prefix list names
        # them, and a row per provider nobody asked for would be noise.
        _tdd_names="$_tdd_names ${ANTHROPIC__API_KEY+$_TDD_VARS_ANTHROPIC} ${OPENAI__API_KEY+$_TDD_VARS_OPENAI}"
        # shellcheck disable=SC2046
        _tdd_vars_show_group Secrets secrets $(printf '%s' "$_tdd_names")
    fi
    _tdd_ok "${_tdd_rows%
}" "\"vars\":[$_tdd_json],\"group\":\"$_tdd_group\",\"revealed\":$([ "$_tdd_reveal" = 1 ] && echo true || echo false)"
}
