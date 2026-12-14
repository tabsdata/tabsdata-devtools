#
# Copyright 2026 Tabsdata Inc.
#
"""The data-quality lanes: an area each, its DQ case modules under functions/
(``CASE = DQCase(...)``, see lib/xpharness/dq.py). `lib/xpharness/gen.py write`
turns this into the lanes' wiring and suites. The volume runs are in _trends/,
run only when named."""

TITLE = "API -- data quality"
# The groups this dir's lanes are in: the smoke scripts' (smoke-<x>.sh runs
# @smoke_<x>), smoke_snow being what runs against tabsdata on Snowflake.
SUITE_GROUPS = ["smoke_aks", "smoke_eks", "smoke_gke", "smoke_km", "smoke_snow"]

AREAS = {
    "classifiers": (
        "Boolean classifiers with Enrich + Summary: sign (IsPositive, IsNegative, "
        "IsZero and the or-zero / not-zero variants), null and NaN (IsNull, IsNan, "
        "their negations and IsNullOrNan / IsNotNullNorNan), a Boolean column (IsTrue, "
        "IsFalse), membership (IsIn, IsNotIn), range (IsBetween, IsNotBetween, "
        "closed_on) and strings (HasLength, Matches, DoesNotMatch); a null row the "
        "NULL(255) sentinel, a NaN row NAN(254), unless a classifier folds them.",
        [
            "dq_is_positive",
            "dq_is_negative",
            "dq_is_zero",
            "dq_is_positive_or_zero",
            "dq_is_negative_or_zero",
            "dq_is_not_zero",
            "dq_is_null",
            "dq_is_not_null",
            "dq_is_nan",
            "dq_is_not_nan",
            "dq_is_null_or_nan",
            "dq_is_not_null_nor_nan",
            "dq_is_true",
            "dq_is_false",
            "dq_is_in",
            "dq_is_not_in",
            "dq_is_between",
            "dq_is_not_between",
            "dq_has_length",
            "dq_matches",
            "dq_does_not_match",
        ],
    ),
    "categorizers": (
        "ScaleCategorizer over each scale (linear, logarithmic, exponential, "
        "monomial, identity): the bin each value falls in, underflow and overflow, "
        "and the category summary's histogram.",
        [
            "dq_linear_scale",
            "dq_logarithmic_scale",
            "dq_exponential_scale",
            "dq_monomial_scale",
            "dq_identity_scale",
            "dq_scale_categorizer",
        ],
    ),
    "operators": (
        "Operators beyond Enrich + Summary: Enrich(to_table) and a custom Summary "
        "table, Filter (moves the rows its criteria selects to to_table) and Select "
        "(copies them), a Fail that does not fire, several classifiers, columns and "
        "operators in one action, and include_quality_columns.",
        [
            "dq_enrich_to_table",
            "dq_summary_custom",
            "dq_filter",
            "dq_select",
            "dq_multi_classifier",
            "dq_fail_ok",
            "dq_multi_column",
            "dq_multi_operator",
            "dq_include_quality_columns",
        ],
    ),
    "criteria": (
        "The criteria operators act on: AnyFailed, InBins and NotInBins over a "
        "category, and a PercentThreshold Fail gate that holds.",
        ["dq_any_failed", "dq_filter_in_bins", "dq_not_in_bins", "dq_fail_percent"],
    ),
}
