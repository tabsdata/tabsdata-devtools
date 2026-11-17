#
# Copyright 2026 Tabsdata Inc.
#
# `env set --anthropic --openai my_llm` with no crypto key, then `env set
# --anthropic=claude` with one, then `env unset --anthropic --openai`, in the
# PowerShell half, against a tdd-exe that answers `_1p fetch` and `system
# info`. After each prints `STATUS _TDD_CRYPTO_KEY ANTHROPIC__API_KEY
# OPENAI__API_KEY`, `unset` for a variable that is not set; last, `bad STATUS`
# for a name that cannot be a system's.
#
#   pwsh -File ai_keys.ps1 COMMON_PS1 ENV_PS1

# Arguments come from $args, never param(): -File reads an argument that
# starts with `-` (an option name) as a parameter name.
$CommonPs1, $EnvPs1 = $args

. $CommonPs1
function tdd_fn_register { param($Name, $Summary) }
. $EnvPs1

$names = '_TDD_CRYPTO_KEY', 'ANTHROPIC__API_KEY', 'OPENAI__API_KEY'
foreach ($name in $names) { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
function Report {
    $values = foreach ($name in $names) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if ($null -eq $value) { 'unset' } else { $value }
    }
    [Console]::Out.WriteLine("$($global:_TDD_RC)|$($values -join '|')")
}

_tdd_cmd_reset
tddfn_env @('set', '--anthropic', '--openai', 'my_llm') *> $null
Report
_tdd_cmd_reset
tddfn_env @('set', '--anthropic=claude') *> $null
Report
_tdd_cmd_reset
tddfn_env @('unset', '--anthropic', '--openai') *> $null
Report
_tdd_cmd_reset
tddfn_env @('set', '--openai', '9llm') *> $null
[Console]::Out.WriteLine("bad $($global:_TDD_RC)")
