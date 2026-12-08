#
# Copyright 2026 Tabsdata Inc.
#
# Sets one variable for every `env unset` selection, runs `env unset --all` in
# the POSIX half and prints its status, then each variable that survived it,
# one per line.
#
#   unset_all.sh COMMON_SH ENV_SH

common_sh=$1
env_sh=$2
set --
. "$common_sh"
. "$env_sh" 2>/dev/null

# The positional parameters, not a string to split: zsh does not split one.
set -- _TDD_CRYPTO_KEY _TDD_SYSTEMS XPSYS__USER UV_PUBLISH_USERNAME UV_PUBLISH_PASSWORD \
    TD_SOMETHING UV_INDEX PIP_EXTRA_INDEX_URL UV_EXTRA_INDEX_URL UV_INDEX_STRATEGY UV_DEFAULT_INDEX PIP_INDEX_URL \
    UV_INDEX_URL ANTHROPIC__API_KEY OPENAI__API_KEY KEEP_ME
for name in "$@"; do export "$name=x"; done
export _TDD_SYSTEMS=XPSYS

_tdd_cmd_reset
tddfn_env unset --all >/dev/null 2>&1
printf '%s\n' "$?"
for name in "$@"; do
    if [ -n "$(eval "printf '%s' \"\${$name+x}\"")" ]; then printf '%s\n' "$name"; fi
done
