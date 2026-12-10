#
# Copyright 2026 Tabsdata Inc.
#
"""The TableFrame API's known divergences from polars, compared straight, so
the lane fails while they diverge -- and some of them fail its transaction, when
the server writes the result -- and passes once tabsdatak fixes them. A `_` dir:
run by name only, `--suite api/tableframe/_divergences`."""

TITLE = "API -- TableFrame -- known divergences"

AREAS = {
    "divergences": (
        "rename by callable, unique and group_by reductions over the system "
        "columns, column subscription.",
        ["tf_failing"],
    ),
}
