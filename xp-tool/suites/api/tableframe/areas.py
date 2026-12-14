#
# Copyright 2026 Tabsdata Inc.
#
"""The TableFrame API's lanes: an area each, its case modules under functions/.
`lib/xpharness/gen.py write` turns this into the lanes' wiring and suites."""

TITLE = "API -- TableFrame"
# The groups this dir's lanes are in: the smoke scripts' (smoke-<x>.sh runs
# @smoke_<x>), smoke_snow being what runs against tabsdata on Snowflake.
SUITE_GROUPS = ["smoke_aks", "smoke_eks", "smoke_gke", "smoke_km", "smoke_snow"]

AREAS = {
    "shape": (
        "Column-shaping frame operations: select, with_columns, rename, drop, cast, "
        "unnest, slicing, several outputs.",
        [
            "tf_select",
            "tf_split",
            "tf_with_columns",
            "tf_rename",
            "tf_drop",
            "tf_cast",
            "tf_unnest",
            "tf_getitem",
            "tf_frame_params",
        ],
    ),
    "rows": (
        "Row-set and row-order frame operations: filter, unique, drop_nulls/nans, "
        "fill_null/nan, sort, head/tail/slice, clear.",
        [
            "tf_filter",
            "tf_unique",
            "tf_drop_nulls",
            "tf_drop_nans",
            "tf_fill_null",
            "tf_fill_nan",
            "tf_sort",
            "tf_slice",
            "tf_clear",
        ],
    ),
    "combine": (
        "Frames combined: every join strategy, keys and suffixes, multi-way joins, "
        "and concat with its None/empty contract.",
        ["tf_join", "tf_join_multi", "tf_concat"],
    ),
    "aggregation": (
        "Aggregations by group and over the frame -- a table per aggregation "
        "function, null handling stated -- and group_by's agg and reductions.",
        ["tf_agg_semantics", "tf_expr_agg", "tf_expr_firstlast", "tf_group_by_agg",
         "tf_group_by_reductions"],
    ),
    "window": (
        "Window expressions, results stated: over (partition keys, order, mapping "
        "strategies), rank, diff, shift, cum_sum, forward_fill, sort_by.",
        ["tf_window_semantics", "tf_expr_window", "tf_expr_rank_diff"],
    ),
    "conditional": (
        "when/then/otherwise, results stated: null predicates, branches' types, "
        "nesting, inside aggregations, windows, coalesce and filters.",
        ["tf_when_semantics", "tf_expr_when"],
    ),
    "operators": (
        "Arithmetic, comparison and boolean operators and methods, unary and "
        "reflected.",
        [
            "tf_expr_arith_ops",
            "tf_expr_arith_methods",
            "tf_expr_unary_ops",
            "tf_expr_reflected_ops",
            "tf_expr_cmp_ops",
            "tf_expr_cmp_methods",
            "tf_expr_bool_ops",
            "tf_expr_bool_methods",
        ],
    ),
    "math": (
        "Math expressions: trigonometric, hyperbolic, exp/log, special functions, "
        "rounding, clip and sign.",
        ["tf_expr_trig", "tf_expr_hyper", "tf_expr_explog", "tf_expr_special",
         "tf_expr_round", "tf_expr_clip_sign"],
    ),
    "nulls": (
        "Null and NaN expressions.",
        ["tf_expr_null", "tf_expr_nan"],
    ),
    "selection": (
        "Expressions that pick or combine values: is_in/is_between, literals, "
        "reinterpret, filter/slice, wildcards and the horizontal functions.",
        [
            "tf_expr_isin_between",
            "tf_expr_misc",
            "tf_lit",
            "tf_expr_reinterpret",
            "tf_expr_filter_slice",
            "tf_expr_params",
            "tf_expr_wildcard",
            "tf_expr_horizontal",
        ],
    ),
    "string": (
        "The str namespace.",
        [
            "tf_str_case",
            "tf_str_len",
            "tf_str_strip",
            "tf_str_pad",
            "tf_str_contains",
            "tf_str_replace",
            "tf_str_slice",
            "tf_str_extract",
            "tf_str_parse",
            "tf_str_params",
        ],
    ),
    "datetime": (
        "The dt namespace: components, extraction, boundaries, conversion, "
        "durations, time zones.",
        [
            "tf_dt_component",
            "tf_dt_component2",
            "tf_dt_extract",
            "tf_dt_boundary",
            "tf_dt_convert",
            "tf_dt_duration",
            "tf_dt_tz",
            "tf_dt_more",
        ],
    ),
    "nested": (
        "The list, struct and bin namespaces, and the SHA-256 digest.",
        ["tf_expr_nested", "tf_expr_sha256"],
    ),
    "types": (
        "Every data type through a frame, and is_empty.",
        ["tf_dtypes", "tf_is_empty"],
    ),
}
