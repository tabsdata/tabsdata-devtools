#
# Copyright 2026 Tabsdata Inc.
#
"""The smoke lane: the whole harness -- publisher, a transformer, the verifier,
the verdict step -- over one small frame, in the fewest runs a lane makes."""

TITLE = "TEST"
# The smoke scripts' groups this dir's lanes are in (smoke-<x>.sh runs @smoke_<x>).
SUITE_GROUPS = ["smoke_aks", "smoke_eks", "smoke_gke", "smoke_km"]

AREAS = {
    "smoke": (
        "A publisher's table through a transformer, checked against stated results.",
        ["smoke_cases"],
    ),
}
