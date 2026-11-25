#
# Copyright 2026 Tabsdata Inc.
#
"""Expr namespaces — ``list.len list.eval list.any list.drop_nulls``, ``struct.field struct.json_encode``, ``bin.encode``, ``str.strptime``."""
from __future__ import annotations

import polars as pl
from tabsdatak.api import TableFrameSpec, TableFramesSpec, publisher, subscriber, transformer
from tabsdatak.conn.dev import DataGenSrc, TrashDest
from tabsdatak.tableframe import TableFrame
from tabsdatak.tableframe.functions import concat

try:
    from ._harness import OPS, SRC, Check, TFCase, unordered_equal
except ImportError:
    from _harness import OPS, SRC, Check, TFCase, unordered_equal

_INPUT = pl.DataFrame({
    "id": [1, 2, 3],
    "a": [1, None, 3],
    "b": [10, 20, None],
    "s": ["2026-01-15", "2026-02-20", "2026-03-05"],
})
CASE = TFCase(
    inputs={"ne_in": _INPUT},
    checks=[
        Check("ne_list_len", lambda f, t: t.select("id", f.concat_list("a", "b").list.len().alias("r")), unordered_equal),
        Check("ne_list_drop_nulls", lambda f, t: t.select("id", f.concat_list("a", "b").list.drop_nulls().alias("r")), unordered_equal),
        Check("ne_list_eval", lambda f, t: t.select("id", f.concat_list("a", "b").list.eval(f.element() * 2).alias("r")), unordered_equal),
        Check("ne_list_any", lambda f, t: t.select("id", f.concat_list("a", "b").list.eval(f.element() > 15).list.any().alias("r")), unordered_equal),
        Check("ne_list_any_nulls", lambda f, t: t.select("id", f.concat_list(f.col("a") > 2, f.col("b") > 15).list.any(ignore_nulls=False).alias("r")), unordered_equal),
        Check("ne_struct_field", lambda f, t: t.select("id", f.struct("a", "s").struct.field("s").alias("r")), unordered_equal),
        Check("ne_struct_fields", lambda f, t: t.select("id", f.struct(x="a", y="b").struct.field("x", "y")), unordered_equal),
        Check("ne_struct_json", lambda f, t: t.select("id", f.struct("a", "s").struct.json_encode().alias("r")), unordered_equal),
        Check("ne_bin_hex", lambda f, t: t.select("id", f.col("s").cast(pl.Binary).bin.encode("hex").alias("r")), unordered_equal),
        Check("ne_bin_base64", lambda f, t: t.select("id", f.col("s").cast(pl.Binary).bin.encode("base64").alias("r")), unordered_equal),
        Check("ne_strptime_date", lambda f, t: t.select("id", f.col("s").str.strptime(pl.Date, "%Y-%m-%d").alias("r")), unordered_equal),
        Check("ne_strptime_datetime", lambda f, t: t.select("id", f.col("s").str.strptime(pl.Datetime, "%Y-%m-%d").alias("r")), unordered_equal),
        Check("ne_strptime_lenient", lambda f, t: t.select("id", f.col("s").str.strptime(pl.Date, "%Y-%m-15", strict=False).alias("r")), unordered_equal),
    ],
)


@publisher(source=DataGenSrc(data=CASE.data), output_tables=["ne_in"])
def ne_pub(t: TableFrameSpec) -> TableFrameSpec:
    return t


@transformer(input_tables=[f"{SRC}/ne_in@NEW"], output_tables=CASE.output_names)
def ne_tfr(
    t_versions: TableFramesSpec,
) -> tuple[
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
    TableFrameSpec,
]:
    t = concat(t_versions or [])
    return CASE.transform(t)


@subscriber(destination=TrashDest(), input_tables=[f"{OPS}/{n}" for n in CASE.output_names])
def ne_sub(
    c0: TableFrameSpec,
    c1: TableFrameSpec,
    c2: TableFrameSpec,
    c3: TableFrameSpec,
    c4: TableFrameSpec,
    c5: TableFrameSpec,
    c6: TableFrameSpec,
    c7: TableFrameSpec,
    c8: TableFrameSpec,
    c9: TableFrameSpec,
    c10: TableFrameSpec,
    c11: TableFrameSpec,
    c12: TableFrameSpec,
) -> TableFrameSpec:
    CASE.verify([c0, c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12])
    return TableFrame.empty()
