#
# Copyright 2026 Tabsdata Inc.
#
# `env set --sys pg --domain my_dom`, then `env unset --sys pg --domain
# my_dom`, in the POSIX half, against a tdd-exe that answers `info`. After set
# prints `STATUS` and each descriptor variable as NAME=VALUE; after unset,
# `STATUS` and each of them still set -- PG_OTHER, unrelated, must be; last,
# `bad STATUS` for a name that cannot be a prefix.
#
#   descriptor.sh COMMON_SH ENV_SH

common_sh=$1
env_sh=$2
set --
. "$common_sh"
. "$env_sh" 2>/dev/null

export PG_OTHER=keep
_tdd_cmd_reset
tddfn_env set --sys pg --domain my_dom >/dev/null 2>&1
printf '%s\n' "$?"
for name in PG__HOST PG__PASSWORD MY_DOM__HOST MY_DOM__PASSWORD; do
    printf '%s=%s\n' "$name" "$(eval "printf '%s' \"\${$name-unset}\"")"
done
_tdd_cmd_reset
tddfn_env unset --sys pg --domain my_dom >/dev/null 2>&1
printf '%s\n' "$?"
for name in PG__HOST PG__PASSWORD MY_DOM__HOST MY_DOM__PASSWORD PG_OTHER; do
    if [ -n "$(eval "printf '%s' \"\${$name+x}\"")" ]; then printf '%s\n' "$name"; fi
done
_tdd_cmd_reset
tddfn_env set --sys 9pg >/dev/null 2>&1
printf 'bad %s\n' "$?"
