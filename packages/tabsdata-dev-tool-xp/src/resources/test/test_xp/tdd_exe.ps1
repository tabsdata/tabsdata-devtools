#Requires -Version 7.0
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe under snow.ps1, the twin of tdd_exe.sh: logs its
# arguments, a call a line, to $FAKE_CALLS, and answers a query of the
# specifications with $FAKE_SPEC; when that is FAIL, it fails with an error as
# the Snowflake CLI writes one.

$line = $args -join ' '
Add-Content -LiteralPath $env:FAKE_CALLS -Value $line -Encoding utf8NoBOM
if ($line -like '*show specifications*') {
    if ($env:FAKE_SPEC -eq 'FAIL') {
        Write-Output '{'
        Write-Output '    "error": "000606 (57P03): No active warehouse selected in the current session.\n",'
        Write-Output '    "type": "CliSqlError",'
        Write-Output '    "exit_code": 1'
        Write-Output '}'
        [Console]::Error.WriteLine('snow exited with status 1')
        exit 1
    }
    Write-Output $env:FAKE_SPEC
}
exit 0
