#Requires -Version 7.0
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for tdd-exe under snow.ps1, the twin of tdd_exe.sh: logs its
# arguments, a call a line, to $FAKE_CALLS, and answers a query of the
# specifications with $FAKE_SPEC, or with $FAKE_SPEC_AFTER once an approval was
# asked for, when that is set; when the answer is FAIL, it fails with an error
# as the Snowflake CLI writes one. An approval fails as the CLI does when
# $FAKE_APPROVE is FAIL.

$line = $args -join ' '
$answer = $env:FAKE_SPEC
if ($env:FAKE_SPEC_AFTER -and (Test-Path -LiteralPath $env:FAKE_CALLS) -and
    (Select-String -LiteralPath $env:FAKE_CALLS -SimpleMatch 'approve specification' -Quiet)) {
    $answer = $env:FAKE_SPEC_AFTER
}
Add-Content -LiteralPath $env:FAKE_CALLS -Value $line -Encoding utf8NoBOM
if ($line -like '*approve specification*' -and $env:FAKE_APPROVE -eq 'FAIL') {
    Write-Output '{'
    Write-Output '    "error": "003001 (42501): Insufficient privileges to operate on application.\n",'
    Write-Output '    "type": "CliSqlError",'
    Write-Output '    "exit_code": 1'
    Write-Output '}'
    exit 1
}
if ($line -like '*show specifications*') {
    if ($answer -eq 'FAIL') {
        Write-Output '{'
        Write-Output '    "error": "000606 (57P03): No active warehouse selected in the current session.\n",'
        Write-Output '    "type": "CliSqlError",'
        Write-Output '    "exit_code": 1'
        Write-Output '}'
        [Console]::Error.WriteLine('snow exited with status 1')
        exit 1
    }
    Write-Output $answer
}
exit 0
