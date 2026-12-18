#
# Copyright 2026 Tabsdata Inc.
#
# A run resumed at a stage: the stages before it do not run, what they left in
# the shell is restored, and the rest runs as always.
#
#   from_stage.sh ENGINE LOG FROM
#
# `tdd _smoke` is the toolset's own `_smoke` program, $SMOKE_ENGINE.

tdd() {
    [ "$1" = _smoke ] || return 127
    shift
    "$SMOKE_ENGINE" "$@"
}

engine=$1
log=$2
from=$3
set --
. "$engine"

STAGE_NAMES=(make use check cleanup)
common_from_stage "$from" || exit 1
VALUE=""
common_init "$log" 0
if common_stage make "make something"; then
    common_run echo made-it
    VALUE=made
else
    VALUE=restored
fi
if common_stage use "use it"; then
    common_run echo "used-$VALUE"
fi
if common_stage check "check it"; then
    common_run test -n "$VALUE"
fi
if common_stage cleanup "clean up"; then
    common_run echo "cleaned-$VALUE"
fi
common_finish
