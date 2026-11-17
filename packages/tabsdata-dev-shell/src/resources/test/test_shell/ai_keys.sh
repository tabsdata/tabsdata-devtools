#
# Copyright 2026 Tabsdata Inc.
#
# `env set --anthropic --openai my_llm` with no crypto key, then `env set
# --anthropic=claude` with one, then `env unset --anthropic --openai`, in the
# POSIX half, against a tdd-exe that answers `_1p fetch` and `system info`.
# After each prints `STATUS _TDD_CRYPTO_KEY ANTHROPIC__API_KEY OPENAI__API_KEY`,
# `unset` for a variable that is not set; last, `bad STATUS` for a name that
# cannot be a system's.
#
#   ai_keys.sh COMMON_SH ENV_SH

common_sh=$1
env_sh=$2
set --
. "$common_sh"
. "$env_sh" 2>/dev/null

unset _TDD_CRYPTO_KEY ANTHROPIC__API_KEY OPENAI__API_KEY
report() {
    printf '%s|%s|%s|%s\n' "$1" "${_TDD_CRYPTO_KEY-unset}" "${ANTHROPIC__API_KEY-unset}" "${OPENAI__API_KEY-unset}"
}

_tdd_cmd_reset
tddfn_env set --anthropic --openai my_llm >/dev/null 2>&1
report "$?"
_tdd_cmd_reset
tddfn_env set --anthropic=claude >/dev/null 2>&1
report "$?"
_tdd_cmd_reset
tddfn_env unset --anthropic --openai >/dev/null 2>&1
report "$?"
_tdd_cmd_reset
tddfn_env set --openai 9llm >/dev/null 2>&1
printf 'bad %s\n' "$?"
