#
# Copyright 2026 Tabsdata Inc.
#
# A script under `set -e` calling the tdd function: $1 is the loader to source,
# $2 the command word. A call that succeeds must let it go on; one that fails
# must stop it.

set -e
# shellcheck disable=SC1090
. "$1"
tdd "$2" run
echo "after ok"
tdd "$2" fail
echo "after failure"
