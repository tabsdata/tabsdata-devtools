#Requires -Version 7.0
#
# Copyright 2026 Tabsdata Inc.
#
# `tdd xp --post-conn snow`: run after each connection xp creates, for a tabsdata
# Snowflake Native App instance. The twin of snow.sh, which xp runs under a
# POSIX shell, call for call: the same `tdd admin snow` commands, messages and
# exits.
#
# Creating the connection made the app ask for the hosts its connector reaches:
# the specification CON_<CONNECTION_ID>, pending until an administrator approves
# it (Snowsight: the app's Configurations > External access integrations). This
# approves its latest sequence when that one is pending, as `snowplow connect`
# does for every specification of the app -- only this connection's here:
# collections are created several at once, and each run of this script owns one
# specification, so no two runs approve the same one.
#
# Reads one JSON document on stdin -- project, project_id, collection,
# collection_id, connection_id and connection -- and uses only connection_id.
# Runs `tdd admin snow`, the Snowflake CLI as the administrator the
# `adminsnowflake` system holds (TDD_SNOW_SYS names another), whose credentials
# tdd reads with the crypto key the shell exports; this script handles none. The
# app is `tabsdata_dojo`, or TDD_SNOW_APP.

$ErrorActionPreference = 'Stop'

function Fail([string] $message) {
    [Console]::Error.WriteLine("snow: $message")
    exit 1
}

$utf8 = [System.Text.UTF8Encoding]::new($false)
$doc = [System.IO.StreamReader]::new([Console]::OpenStandardInput(), $utf8).ReadToEnd()
$id = ''
try {
    $id = [string] (ConvertFrom-Json -InputObject $doc).connection_id
} catch {
    $id = ''
}
if ($id -cnotmatch '^[A-Za-z0-9_]+$') { Fail 'no connection_id in the document' }
$app = if ($env:TDD_SNOW_APP) { $env:TDD_SNOW_APP } else { 'tabsdata_dojo' }
if ($app -cnotmatch '^[A-Za-z0-9_]+$') { Fail "TDD_SNOW_APP '$app' is no Snowflake application name" }
$spec = "CON_$($id.ToUpperInvariant())"

# tdd is a shell function, which a script cannot call: its executable, in the
# tdd dir xp runs from (TDD_DIR), else one on PATH.
if ($env:TDD_DIR) {
    $bin, $exe = if ($IsWindows) { 'Scripts', 'tdd-exe.exe' } else { 'bin', 'tdd-exe' }
    $tdd = @((Join-Path $env:TDD_DIR 'tdd-venvs' 'tdd' $bin $exe), '--dir', $env:TDD_DIR)
} else {
    $found = Get-Command -Name tdd-exe -CommandType Application, ExternalScript -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $found) { Fail "no tdd to run 'tdd admin snow' with: TDD_DIR is not set" }
    $tdd = @($found.Source)
}
$tdd += 'admin', 'snow'
if ($env:TDD_SNOW_SYS) { $tdd += '--sys', $env:TDD_SNOW_SYS }
$program, $arguments = $tdd

# What the CLI said when it failed: its JSON error's message, so xp's summary,
# which shows the last line, says why.
function Said([string[]] $lines) {
    foreach ($line in $lines) {
        if ($line -match '^\s*"error": *"(.*)",?\s*$') {
            return ': ' + ($Matches[1] -replace '\\n$', '')
        }
    }
    return ''
}

# A plain SHOW: it needs no warehouse, which the admin system may not name (a
# pipe over it, `->>`, would). The CLI writes a field a line, so the latest
# sequence of the specification is picked here, a row at a time, as snow.sh's
# awk does.
# Split again: a native program's output comes a line an item, a script's may
# come as one string.
$out = @((& $program @arguments sql --format JSON -q "show specifications in application $app") -split '\r?\n')
if ($LASTEXITCODE -ne 0) { Fail "cannot read the specifications of the application $app$(Said $out)" }
$sequence = ''
$status = ''
$name = ''; $seq = ''; $st = ''
foreach ($line in $out) {
    switch -Regex ($line) {
        '^\s*\{' { $name = ''; $seq = ''; $st = '' }
        '^\s*"name": "([^"]*)"' { $name = $Matches[1].ToUpperInvariant() }
        '^\s*"sequence_number": "?([0-9]+)' { $seq = $Matches[1] }
        '^\s*"status": "([^"]*)"' { $st = $Matches[1] }
        '^\s*\}' {
            if ($name -ceq $spec -and $seq -and (-not $sequence -or [int64] $seq -gt [int64] $sequence)) {
                $sequence = $seq
                $status = $st
            }
        }
    }
}

if (-not $sequence) {
    Write-Output "snow: the application $app has no specification ${spec}: the connection asked for no hosts"
    exit 0
}
switch -CaseSensitive ($status) {
    'APPROVED' {
        Write-Output "snow: $spec of the application $app is approved at sequence $sequence"
        exit 0
    }
    'PENDING' { }
    default {
        $state = if ($status) { $status } else { 'of no status' }
        Fail "$spec of the application $app is $state at sequence $sequence; only a pending one is approved"
    }
}
$out = @((& $program @arguments sql --format JSON -q "alter application $app approve specification $spec sequence_number = $sequence") -split '\r?\n')
if ($LASTEXITCODE -ne 0) { Fail "cannot approve $spec of the application $app at sequence $sequence$(Said $out)" }
Write-Output "snow: $spec of the application $app approved at sequence $sequence"
