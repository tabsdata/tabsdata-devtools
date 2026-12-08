#
# Copyright 2026 Tabsdata Inc.
#
# `env set --pypi-uv-publish`, then `env unset --pypi-uv-publish`, in the POSIX half;
# after each prints `STATUS UV_PUBLISH_USERNAME UV_PUBLISH_PASSWORD`, `unset` for a
# variable that is not set.
#
#   pypi_uv_publish.sh COMMON_SH ENV_SH

common_sh=$1
env_sh=$2
set --
. "$common_sh"
. "$env_sh" 2>/dev/null

for action in set unset; do
    _tdd_cmd_reset
    tddfn_env "$action" --pypi-uv-publish >/dev/null 2>&1
    printf '%s %s %s\n' "$?" "${UV_PUBLISH_USERNAME-unset}" "${UV_PUBLISH_PASSWORD-unset}"
done
