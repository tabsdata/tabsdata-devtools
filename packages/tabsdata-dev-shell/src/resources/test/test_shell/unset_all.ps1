#
# Copyright 2026 Tabsdata Inc.
#
# Sets one variable for every `env unset` selection, runs `env unset --all` in
# the PowerShell half and prints its status, then each variable that survived
# it, one per line.
#
#   pwsh -File unset_all.ps1 COMMON_PS1 ENV_PS1

# Arguments come from $args, never param(): -File reads an argument that
# starts with `-` (an option name) as a parameter name.
$CommonPs1, $EnvPs1 = $args

. $CommonPs1
function tdd_fn_register { param($Name, $Summary) }
. $EnvPs1

$names = @(
    '_TDD_CRYPTO_KEY', '_TDD_SYSTEMS', 'XPSYS__USER', 'UV_PUBLISH_USERNAME', 'UV_PUBLISH_PASSWORD',
    'TD_SOMETHING', 'UV_INDEX', 'PIP_EXTRA_INDEX_URL', 'UV_EXTRA_INDEX_URL', 'UV_INDEX_STRATEGY',
    'UV_DEFAULT_INDEX', 'PIP_INDEX_URL', 'UV_INDEX_URL', 'ANTHROPIC__API_KEY', 'OPENAI__API_KEY',
    'KEEP_ME'
)
foreach ($name in $names) { Set-Item "Env:$name" 'x' }
Set-Item Env:_TDD_SYSTEMS 'XPSYS'

_tdd_cmd_reset
tddfn_env @('unset', '--all') *> $null
[Console]::Out.WriteLine("$($global:_TDD_RC)")
foreach ($name in $names) {
    if ($null -ne [Environment]::GetEnvironmentVariable($name)) { [Console]::Out.WriteLine($name) }
}
