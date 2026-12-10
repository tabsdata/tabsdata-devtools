#
# Copyright 2026 Tabsdata Inc.
#
"""TableFrame.grok's lane: the world model's CSV read back as a log and split
with grok. Its case modules under functions/ (gk_world.py: the shared lines
and the op builder). `lib/xpharness/gen.py write` turns this into the lane's
wiring and suite."""

TITLE = "API -- grok"
# The smoke scripts' groups this dir's lanes are in (smoke-<x>.sh runs @smoke_<x>).
SUITE_GROUPS = ["smoke_km"]

# The file domain the cases read their lines from: it stages each world entity
# as csv/<entity>_<stamp>.csv.
SOURCE_DOMAIN = {"name": "world_xs", "system": "fs", "model": "world", "size": 1}

AREAS = {
    "world_csv": (
        "The world model's CSV read as LOG lines (file, message) and split with "
        "TableFrame.grok: the field split, what a ColumnDefinition controls (name, "
        "dtype, column order), the null contract for a line that does not match, "
        "and messy lines (%{GREEDYDATA}/%{DATA}, quoted fields, an expression).",
        ["gk_split", "gk_rename", "gk_types", "gk_nomatch", "gk_country"],
    ),
}
