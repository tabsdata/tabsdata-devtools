#
# Copyright 2026 Tabsdata Inc.
#
"""xpharness -- the checks every suites2 lane makes, and how they are judged.

A lane's suite names this dir its ``local_pkg`` (``{"local_pkg": "lib"}``), so
its functions import it on the worker and its python steps on their path.

The shape of an API lane (``api/tableframe/<area>``)::

    <area>_pub        @publisher, collection ``src``: every input table of the
                      area, from in-process polars frames (``DataGenSrc``).
    <area>_ops_<g>    @transformer, collection ``ops``: the operations under
                      test, one result table per check, plus
                      ``<area>_errors_<g>`` -- the checks whose op raised.
    <area>_verify     @transformer, collection ``ops``: every result table and
                      every errors table in, one table out --
                      ``<area>_verdict``, a row per check: name, case, status,
                      detail. It never raises, so one bad check hides no other.
    verdict step      python step tagged ``check``: reads the verdict and fails
                      the lane naming every check that failed.

A lane is a handful of function runs whatever its number of checks: one
publisher, a transformer per ``MAX_GROUP`` checks, one verifier.

Modules:

* ``cases``   -- `Check` and `TFCase`: an operation, its inputs, its expectation.
* ``area``    -- `Area`: the cases of one lane, grouped into transformers, and
                 the verdict (worker side: polars and tabsdatak).
* ``verdict`` -- the statuses and the python step that judges a verdict table
                 (standard library only: a step runs without tabsdatak).
* ``gen``     -- writes each area's wiring module and suite from its cases.
"""
