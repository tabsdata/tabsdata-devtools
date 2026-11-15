#
# Copyright 2026 Tabsdata Inc.
#
# `env set --sys pg --domain my_dom`, then `env unset --sys pg --domain
# my_dom`, in the PowerShell half, against a tdd-exe that answers `info`. After
# set prints `STATUS` and each descriptor variable as NAME=VALUE; after unset,
# `STATUS` and each of them still set -- PG_OTHER, unrelated, must be; last,
# `bad STATUS` for a name that cannot be a prefix.
#
#   pwsh -File descriptor.ps1 COMMON_PS1 ENV_PS1

# Arguments come from $args, never param(): -File reads an argument that
# starts with `-` (an option name) as a parameter name.
$CommonPs1, $EnvPs1 = $args

. $CommonPs1
function tdd_fn_register { param($Name, $Summary) }
. $EnvPs1

function Out([string]$Line) { [Console]::Out.WriteLine($Line) }

$env:PG_OTHER = 'keep'
_tdd_cmd_reset
tddfn_env @('set', '--sys', 'pg', '--domain', 'my_dom') *> $null
Out "$($global:_TDD_RC)"
foreach ($name in 'PG__HOST', 'PG__PASSWORD', 'MY_DOM__HOST', 'MY_DOM__PASSWORD') {
    $value = [Environment]::GetEnvironmentVariable($name)
    Out "$name=$(if ($null -eq $value) { 'unset' } else { $value })"
}
_tdd_cmd_reset
tddfn_env @('unset', '--sys', 'pg', '--domain', 'my_dom') *> $null
Out "$($global:_TDD_RC)"
foreach ($name in 'PG__HOST', 'PG__PASSWORD', 'MY_DOM__HOST', 'MY_DOM__PASSWORD', 'PG_OTHER') {
    if ($null -ne [Environment]::GetEnvironmentVariable($name)) { Out $name }
}
_tdd_cmd_reset
tddfn_env @('set', '--sys', '9pg') *> $null
Out "bad $($global:_TDD_RC)"
