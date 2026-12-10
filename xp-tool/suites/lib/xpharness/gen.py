#
# Copyright 2026 Tabsdata Inc.
#
"""Write, or check, the lanes of an area suite dir from its ``areas.py``.

A suite dir of areas (``api/tableframe``) holds ``areas.py`` -- ``TITLE``, and
``AREAS = {name: (summary, [case module, ...])}`` -- and the case modules under
``functions/``, each a ``CASE = TFCase(...)``. When the cases read files
(``TFCase(reads=...)``), ``SOURCE_DOMAIN`` is the file domain they are read
from (``{"name": ..., "system": "fs", "model": ..., "size": ...}``), and the
area's publisher is a ``LocalFileSrc`` reading them as LOG lines.
``SUITE_GROUPS``, when there, is the suite groups every lane of the dir
declares (``{"suite_groups": [...]}``, right after its ``local_pkg``). For every
area this writes:

* ``functions/area_<name>.py`` -- the lane's functions, their signatures
  spelled out (tdk checks a function's arity against its tables, and finds it
  by its ``def``, so they cannot be made at run time);
* ``<name>.json`` -- the suite: the dev domain (or the source domain), ``src``
  and ``ops``, the functions, a gated trigger, a monitor and the verdict step;
* ``scripts/verdict.py`` -- the step, once per dir.

Run with a Python that has tabsdata (the cases import it)::

    python xp-tool/suites/lib/xpharness/gen.py write xp-tool/suites/api/tableframe
    python xp-tool/suites/lib/xpharness/gen.py check xp-tool/suites/api/tableframe [AREA...]

``check`` fails when a written file is not what ``write`` would write, and runs
every area offline (`Area.selfcheck`), printing its verdict's failing rows.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[1]
HEADER = "#\n# Copyright 2026 Tabsdata Inc.\n#\n"
SPEC = "TableFrameSpec"
SPECS = "TableFramesSpec"

VERDICT_STEP = (
    HEADER
    + '''"""Judge the lane's verdict table (xpharness.verdict, from the suite's local_pkg)."""

import sys

from xpharness.verdict import main

sys.exit(main())
'''
)


def _load(suite_dir: Path):
    for path in (str(LIB), str(suite_dir / "functions")):
        if path not in sys.path:
            sys.path.insert(0, path)
    spec = importlib.util.spec_from_file_location("areas", suite_dir / "areas.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _kind(stems: list[str]) -> str:
    """``Area`` for ``TFCase``s, ``DQArea`` for ``DQCase``s (`xpharness.dq`)."""
    kinds = {type(importlib.import_module(s).CASE).__name__ for s in stems}
    if len(kinds) != 1:
        raise ValueError(f"an area's cases are of one kind: {', '.join(stems)}")
    return "DQArea" if kinds == {"DQCase"} else "Area"


def _area(name: str, stems: list[str]):
    from xpharness.area import Area
    from xpharness.dq import DQArea

    cases = [importlib.import_module(stem).CASE for stem in stems]
    return (DQArea if _kind(stems) == "DQArea" else Area)(name, cases, stems)


def _sig(names: list[str], prefix: str, spec: str = SPEC) -> str:
    return ", ".join(f"{prefix}{i}: {spec}" for i in range(len(names)))


def _ret(n: int) -> str:
    return SPEC if n == 1 else f"tuple[{', '.join([SPEC] * n)}]"


def _def(name: str, params: str, ret: str, body: str) -> str:
    line = f"def {name}({params}) -> {ret}:"
    if len(line) > 88:
        lines = [f"def {name}("]
        lines += [f"    {p.strip()}," for p in params.split(",") if p.strip()]
        if ret.startswith("tuple["):
            inner = ret[len("tuple[") : -1].split(", ")
            lines.append(") -> tuple[")
            lines += [f"    {t}," for t in inner]
            lines.append("]:")
        else:
            lines.append(f") -> {ret}:")
        line = "\n".join(lines)
    return f"{line}\n    {body}\n"


def _publisher(source: str) -> str:
    line = f"@publisher(source={source}, output_tables=AREA.input_names)"
    if len(line) <= 88:
        return line + "\n"
    return (
        f"@publisher(\n    source={source},\n    output_tables=AREA.input_names,\n)\n"
    )


def wiring(name: str, summary: str, stems: list[str]) -> str:
    """The lane's functions module."""
    area = _area(name, stems)
    n_in = len(area.input_names)
    ins = ", ".join(f"t{i}" for i in range(n_in))
    if area.reads:
        imports = [
            f"from tabsdatak.api import {SPEC}, {SPECS}, publisher, transformer\n",
            "from tabsdatak.conn.common.file.typing_ import SrcFileFormat\n",
            "from tabsdatak.conn.localfile import LocalFileSrc\n",
        ]
        source = "LocalFileSrc(paths=AREA.paths, format=SrcFileFormat.LOG)"
        publish = f"AREA.publish({ins})" + ("[0]" if n_in == 1 else "")
        pub_sig = _sig(area.input_names, "t", SPECS)
    else:
        imports = [
            f"from tabsdatak.api import {SPEC}, publisher, transformer\n",
            "from tabsdatak.conn.dev import DataGenSrc\n",
        ]
        source = "DataGenSrc(data=AREA.data)"
        publish = ins
        pub_sig = _sig(area.input_names, "t")
    parts = [
        HEADER,
        f'"""{name}: {summary}\n\nGenerated by xpharness/gen.py from areas.py: do not edit."""\n\n',
        "from __future__ import annotations\n\n",
        *imports,
        (
            "from xpharness.dq import DQArea\n\n"
            if _kind(stems) == "DQArea"
            else "from xpharness.area import Area\n\n"
        ),
        "try:\n",
        *[f"    from . import {s}\n" for s in stems],
        "except ImportError:  # the worker imports a function file top-level\n",
        *[f"    import {s}  # type: ignore[no-redef]\n" for s in stems],
        "\n",
        f"AREA = {_kind(stems)}(\n    {json.dumps(name)},\n    [{', '.join(f'{s}.CASE' for s in stems)}],\n"
        f"    {json.dumps(stems)},\n)\n\n\n",
        _publisher(source),
        _def(f"{name}_pub", pub_sig, _ret(n_in), f"return {publish}"),
    ]
    for g in range(len(area.groups)):
        g_in = area.group_inputs(g)
        g_out = area.group_outputs(g)
        args = ", ".join(f"t{i}" for i in range(len(g_in)))
        parts += [
            "\n\n@transformer(\n",
            f"    input_tables=AREA.group_inputs({g}),\n",
            f"    output_tables=AREA.group_outputs({g}),\n",
            # A DQ area's transformers carry its cases' actions.
            f"    on_tables=AREA.group_actions({g}),\n" if hasattr(area, "group_actions") else "",
            ")\n",
            _def(
                f"{name}_ops_{g}",
                _sig(g_in, "t"),
                _ret(len(g_out)),
                f"return AREA.transform({g}, {args})" + ("[0]" if len(g_out) == 1 else ""),
            ),
        ]
    v_in = area.verify_inputs
    args = ", ".join(f"r{i}" for i in range(len(v_in)))
    parts += [
        "\n\n@transformer(\n",
        "    input_tables=AREA.verify_inputs,\n",
        "    output_tables=[AREA.verdict_table],\n)\n",
        _def(f"{name}_verify", _sig(v_in, "r"), SPEC, f"return AREA.verdict({args})"),
    ]
    return "".join(parts)


def suite(
    title: str,
    name: str,
    summary: str,
    stems: list[str],
    source: dict | None,
    groups: tuple[str, ...] | list[str] = (),
) -> list:
    """The lane's suite, as xp reads it."""
    from xpharness.area import OPS, SRC

    area = _area(name, stems)
    fn = f"functions/area_{name}.py"
    checks = len(area.checks)
    if area.reads:
        if not source or source.get("system") != "fs":
            raise ValueError(
                f"area {name} reads files: areas.py needs SOURCE_DOMAIN, an fs domain"
            )
        domain = "${xp:name(%s)}" % source["name"]
        domains = [{**source, "name": domain}]
        src = {
            "name": SRC,
            "type": "local_file_in",
            "connection_template": "connection-file:connections/local_file_in.yaml",
            "group": "sources",
            "domains": {"D0": domain},
        }
        publishes = (
            f"{name}_pub reads {', '.join(area.paths)} as LOG lines "
            f"(file, message) from the {source.get('model')} model's files to {SRC}"
        )
    else:
        dev = "${xp:name(dev)}"
        domains = [{"name": dev, "system": "dev"}]
        src = {
            "name": SRC,
            "type": "datagen_in",
            "connection_template": "connection-file:connections/datagen_in.yaml",
            "group": "sources",
            "domains": {"D0": dev},
        }
        publishes = f"{name}_pub publishes their inputs to {SRC}"
    return [
        {
            "_comment": f"{title} -- {name}: {summary} {checks} checks from "
            f"{', '.join(stems)}: {publishes}, "
            f"{len(area.groups)} transformer(s) in {OPS} write a table per check, "
            f"{name}_verify writes {area.verdict_table} (a row per check) and the "
            "verdict step fails the lane on any failed, error or fixed row. "
            "Generated by lib/xpharness/gen.py from areas.py.",
        },
        {"local_pkg": "lib"},
        *([{"suite_groups": list(groups)}] if groups else []),
        {"domain-manifest": {"domains": domains}},
        {"collections": [src, {"name": OPS, "type": "transform", "group": "ops"}]},
        {
            "functions": [
                {"collection": SRC, "functionpath": f"{fn}::{name}_pub"},
                *[
                    {"collection": OPS, "functionpath": f"{fn}::{name}_ops_{g}"}
                    for g in range(len(area.groups))
                ],
                {"collection": OPS, "functionpath": f"{fn}::{name}_verify"},
            ]
        },
        {"triggers": [{"collection": SRC, "function": f"{name}_pub"}]},
        {"monitor": {"time_out": "30m"}},
        {
            "actions": [
                {
                    "python": {
                        "name": "verdict",
                        "tags": ["check"],
                        "script": "scripts/verdict.py",
                        "params": [
                            "--proj",
                            "${xp:project}",
                            "--coll",
                            OPS,
                            "--table",
                            area.verdict_table,
                            "--checks",
                            str(checks),
                            "--profile",
                            "${td:profile}",
                        ],
                    }
                }
            ]
        },
    ]


def files(suite_dir: Path) -> dict[Path, str]:
    """Every file `write` writes, by path."""
    areas = _load(suite_dir)
    out: dict[Path, str] = {suite_dir / "scripts" / "verdict.py": VERDICT_STEP}
    for name, (summary, stems) in areas.AREAS.items():
        out[suite_dir / "functions" / f"area_{name}.py"] = wiring(name, summary, stems)
        source = getattr(areas, "SOURCE_DOMAIN", None)
        groups = getattr(areas, "SUITE_GROUPS", ())
        doc = suite(areas.TITLE, name, summary, stems, source, groups)
        out[suite_dir / f"{name}.json"] = json.dumps(doc, indent=2) + "\n"
    return out


def write(suite_dir: Path) -> int:
    for path, text in files(suite_dir).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(suite_dir)}")
    return 0


def check(suite_dir: Path, only: list[str]) -> int:
    failed = 0
    for path, text in files(suite_dir).items():
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            print(f"STALE {path.relative_to(suite_dir)}: run `gen.py write`")
            failed += 1
    areas = _load(suite_dir)
    from xpharness import verdict

    for name, (_summary, stems) in areas.AREAS.items():
        if only and name not in only:
            continue
        before = failed
        for stem in stems:
            for line in importlib.import_module(stem).CASE.selfcheck():
                print(f"FAIL  {name}/{stem}: {line}")
                failed += 1
        rows = _area(name, stems).selfcheck().to_dicts()
        counts: dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
            if row["status"] in verdict.FAILING:
                print(f"FAIL  {name}: {row['status']} {row['name']}: {row['detail']}")
                failed += 1
        print(f"{'ok' if failed == before else 'FAIL'}  {name}: {verdict.summary(counts)}")
    print(f"==== {'FAILED' if failed else 'OK'} ({failed} problem(s)) ====")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("write", "check"))
    parser.add_argument("suite_dir", type=Path)
    parser.add_argument("areas", nargs="*")
    args = parser.parse_args(argv)
    suite_dir = args.suite_dir.resolve()
    if args.action == "write":
        return write(suite_dir)
    return check(suite_dir, args.areas)


if __name__ == "__main__":
    sys.exit(main())
