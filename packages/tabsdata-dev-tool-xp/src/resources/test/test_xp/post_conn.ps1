#Requires -Version 7.0
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for a --post-conn script, the twin of post_conn.sh: keeps the
# document it is handed on stdin in $HOOK_OUT, and fails, saying why, when
# $HOOK_FAIL is set.

$utf8 = [System.Text.UTF8Encoding]::new($false)
$doc = [System.IO.StreamReader]::new([Console]::OpenStandardInput(), $utf8).ReadToEnd()
[System.IO.File]::WriteAllText($env:HOOK_OUT, $doc, $utf8)
if ($env:HOOK_FAIL) {
    [Console]::Error.WriteLine($env:HOOK_FAIL)
    exit 3
}
