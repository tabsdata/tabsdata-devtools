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
# it (Snowsight: the app's Configurations > External access integrations); the
# project's secrets make it ask for theirs, PRJ_<PROJECT_ID>. This approves the
# latest sequence of each when that one is pending, as `snowplow connect` does
# for every specification of the app -- only this connection's and its
# project's here. Collections are created several at once, so two runs may
# approve the project's together: an approval that fails while the
# specification reads approved is taken as done. Each is then read back until
# its latest sequence is approved, approving a newer one the app asked for
# meanwhile, and one the app has yet to ask for is waited for when the
# connection, or the project, declares endpoints: TDD_SNOW_WAIT seconds for
# each (60 by default), reading again every TDD_SNOW_POLL seconds (5). A failed
# check first prints every sequence of the specification Snowflake holds.
#
# Reads one JSON document on stdin -- project, project_id, collection,
# collection_id, connection_id, endpoints, project_endpoints and connection --
# and uses the ids and whether each list of endpoints is empty.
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
$projectId = ''
$connectionHosts = $false
$projectHosts = $false
try {
    $parsed = ConvertFrom-Json -InputObject $doc
    $id = [string] $parsed.connection_id
    $projectId = [string] $parsed.project_id
    $connectionHosts = @($parsed.endpoints).Where({ $null -ne $_ }).Count -gt 0
    $projectHosts = @($parsed.project_endpoints).Where({ $null -ne $_ }).Count -gt 0
} catch {
    $id = ''
}
if ($id -cnotmatch '^[A-Za-z0-9_]+$') { Fail 'no connection_id in the document' }
if ($projectId -cnotmatch '^[A-Za-z0-9_]*$') { Fail 'the project_id of the document is no id' }
$app = if ($env:TDD_SNOW_APP) { $env:TDD_SNOW_APP } else { 'tabsdata_dojo' }
if ($app -cnotmatch '^[A-Za-z0-9_]+$') { Fail "TDD_SNOW_APP '$app' is no Snowflake application name" }
$wait = if ($null -ne $env:TDD_SNOW_WAIT) { $env:TDD_SNOW_WAIT } else { '60' }
$poll = if ($null -ne $env:TDD_SNOW_POLL) { $env:TDD_SNOW_POLL } else { '5' }
foreach ($value in $wait, $poll) {
    if ($value -cnotmatch '^[0-9]+$') { Fail "TDD_SNOW_WAIT and TDD_SNOW_POLL take whole seconds, not '$value'" }
}
$wait = [int] $wait
$poll = [int] $poll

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
# pipe over it, `->>`, would). The CLI writes a field a line, so each sequence
# of the specification is read here, a row at a time, as snow.sh's awk does.
# Split again: a native program's output comes a line an item, a script's may
# come as one string.
function Sequences {
    $out = @((& $program @arguments sql --format JSON -q "show specifications in application $app") -split '\r?\n')
    if ($LASTEXITCODE -ne 0) { Fail "cannot read the specifications of the application $app$(Said $out)" }
    $rows = [System.Collections.Generic.List[object]]::new()
    $row = $null
    foreach ($line in $out) {
        switch -Regex ($line) {
            '^\s*\{' { $row = @{ name = ''; seq = ''; status = ''; asked = ''; changed = ''; hosts = '' } }
            '^\s*"name": "([^"]*)"' { $row.name = $Matches[1].ToUpperInvariant() }
            '^\s*"sequence_number": "?([0-9]+)' { $row.seq = $Matches[1] }
            '^\s*"status": "([^"]*)"' { $row.status = $Matches[1] }
            '^\s*"requested_on": "?([^",]*)' { $row.asked = $Matches[1] }
            '^\s*"status_updated_on": "?([^",]*)' { $row.changed = $Matches[1] }
            '^\s*"definition": ' {
                $row.hosts = if ($line -match 'HOST_PORTS[^\[]*(\[[^\]]*\])') { $Matches[1] -replace '\\"', '' } else { '' }
            }
            '^\s*\}' { if ($row -and $row.name -ceq $spec -and $row.seq) { $rows.Add($row) } }
        }
    }
    return , @($rows | Sort-Object { [int64] $_.seq })
}

# Every sequence of the specification, oldest first, as Snowflake keeps them:
# what a failed check prints before saying why, so a problematic approval shows
# what Snowflake holds, not only what this script expected.
function Write-Sequences {
    $rows = Sequences
    if ($rows.Count -eq 0) {
        [Console]::Error.WriteLine("snow: the application $app holds no sequence of $spec")
        return
    }
    [Console]::Error.WriteLine("snow: what the application $app holds for ${spec}:")
    foreach ($row in $rows) {
        [Console]::Error.WriteLine("snow:   sequence $($row.seq): $($row.status), requested $($row.asked), status changed $($row.changed), hosts $($row.hosts)")
    }
}

# Approve the latest sequence of $spec until it reads approved; $hosts says
# whether the app is to ask for one at all.
function Settle([string] $owner, [bool] $hosts) {
    $approved = ''
    $waited = 0
    while ($true) {
        $rows = Sequences
        $latest = if ($rows.Count -gt 0) { $rows[-1] } else { $null }
        if (-not $latest) {
            if (-not $hosts) {
                Write-Output "snow: the application $app has no specification ${spec}: $owner asked for no hosts"
                return
            }
            $state = 'not asked for yet'
        } else {
            $sequence = $latest.seq
            switch -CaseSensitive ($latest.status) {
                'APPROVED' {
                    Write-Output "snow: $spec of the application $app is approved at sequence $sequence"
                    return
                }
                'PENDING' {
                    if ($sequence -cne $approved) {
                        $out = @((& $program @arguments sql --format JSON -q "alter application $app approve specification $spec sequence_number = $sequence") -split '\r?\n')
                        if ($LASTEXITCODE -eq 0) {
                            Write-Output "snow: $spec of the application $app approved at sequence $sequence"
                        } else {
                            $again = Sequences
                            $now = if ($again.Count -gt 0) { $again[-1] } else { $null }
                            if (-not $now -or $now.seq -cne $sequence -or $now.status -cne 'APPROVED') {
                                Write-Sequences
                                Fail "cannot approve $spec of the application $app at sequence $sequence$(Said $out)"
                            }
                            Write-Output "snow: $spec of the application $app was approved at sequence $sequence meanwhile"
                        }
                        $approved = $sequence
                    }
                    $state = "pending at sequence $sequence"
                }
                default {
                    $status = if ($latest.status) { $latest.status } else { 'of no status' }
                    Write-Sequences
                    Fail "$spec of the application $app is $status at sequence $sequence; only a pending one is approved"
                }
            }
        }
        if ($waited -ge $wait) {
            Write-Sequences
            Fail "$spec of the application $app is still $state after ${wait}s"
        }
        Start-Sleep -Seconds $poll
        $waited += $poll
    }
}

$spec = "CON_$($id.ToUpperInvariant())"
Settle 'the connection' $connectionHosts
if ($projectId -and $projectHosts) {
    $spec = "PRJ_$($projectId.ToUpperInvariant())"
    Settle 'the project' $true
}
