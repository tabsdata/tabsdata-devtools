#
# Copyright 2026 Tabsdata Inc.
#
# `env set --secrets --vault @admin`, then `env set --secrets --vault @prod`
# (no such alias), in the POSIX half; prints each one's status.
#
#   vault_alias.sh COMMON_SH ENV_SH

common_sh=$1
env_sh=$2
set --
. "$common_sh"
. "$env_sh" 2>/dev/null

for vault in @admin @prod; do
    _tdd_cmd_reset
    tddfn_env set --secrets --vault "$vault" >/dev/null 2>&1
    printf '%s\n' "$?"
done
