#
# Copyright 2026 Tabsdata Inc.
#
"""The smoke lane: the whole harness -- publisher, a transformer, the verifier,
the verdict step -- over one small frame, in the fewest runs a lane makes."""

TITLE = "TEST"

AREAS = {
    "smoke": (
        "A publisher's table through a transformer, checked against stated results.",
        ["smoke_cases"],
    ),
}
