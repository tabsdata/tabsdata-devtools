#
# Copyright 2026 Tabsdata Inc.
#
# `env set --secrets --vault '@admin'`, then `env set --secrets --vault
# '@prod'` (no such alias), in the PowerShell half; prints each one's status.
#
#   pwsh -File vault_alias.ps1 COMMON_PS1 ENV_PS1

# Arguments come from $args, never param(): -File reads an argument that
# starts with `-` (an option name) as a parameter name.
$CommonPs1, $EnvPs1 = $args

. $CommonPs1
function tdd_fn_register { param($Name, $Summary) }
. $EnvPs1

foreach ($vault in '@admin', '@prod') {
    _tdd_cmd_reset
    tddfn_env @('set', '--secrets', '--vault', $vault) 2>$null | Out-Null
    [Console]::Out.WriteLine("$($global:_TDD_RC)")
}
