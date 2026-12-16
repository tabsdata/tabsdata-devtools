<!--
Copyright 2026 Tabsdata Inc.
-->

# suites -- the xp suites, by what they test

xp's built-in suites, the default of every `tdd xp` command:

```bash
tdd xp one-shot --suite test/smoke                     # the smoke lane
tdd xp one-shot --suite api/tableframe                 # every lane beneath
tdd xp one-shot --suite cross-cutting-connectors/cdc   # a concern
```

The suites they replaced are in `../suites.old/`, which only `--suites-dir xp-tool/suites.old`
selects; the wheel does not carry them.

Every lane registers its functions with the shared `lib/` as their `local_pkg`, which a function
can import from tdk 2.5.0 (OS-6495): **these suites need a 2.5 server and tdk**. The 2.4 runs
keep the dt branch of their release.

## Layout

```
lib/xpharness/          the harness every lane shares (local_pkg; on the steps' path too)
test/                   the smoke lane: the whole harness over one small frame
api/tableframe/         the TableFrame API, a lane per area (window, conditional, ...)
api/pub-sub/            the decorators' contract
api/data-quality/       a lane per area (classifiers, ...); _trends/ the volume runs
api/grok/
executions/{exec-plans,trxs,fn-runs,workers}/   schedules, transactions, runs, workers
container-connectors/<connector>/   source[_<staging>].json, destination[_<staging>].json; kafka/
cloud-connectors/       a lane per connector, <connector>.json (shared functions/);
                        <connector>_source.json its bulk source's; <connector>[_source]_<staging>.json
                        the same lane staging in a cloud location
cross-cutting-connectors/{incrementals,schema-evolution,cdc}/   a concern across connectors
medallion/m1/            the medallion pipelines; verify_medallion checks every layer
examples/               the getting-started suites (gen_examples.py writes most);
                        grok/, showcase/, demo/, blogs-material/;
                        demo/_live/local: a live project, changing until killed
```

A dir runs every lane beneath it; a `_` dir only when named (a manual lane: a divergence
catalog, a volume run). A concern that spans connectors -- incremental reads,
schema evolution, CDC -- is a dir of `cross-cutting-connectors/`, a lane per connector and mode,
written by its `gen_suites.py`; formats have no dir of their own: the object-store and localfile
lanes write and read back every format.

A lane's project is `xp_<user>_<build>_<YYYYMMDD>T<hhmm>_<leaf>_<n>` (`<name>_<leaf>_<n>` with
`--name`), the leaf its file's name; its description is its path here and the launch time.

A suite group selects lanes across the tree (`--suite @<group>`, `tdd xp list-suites` lists
them). The smoke scripts' are `@smoke_km`, `@smoke_eks`, `@smoke_gke` and `@smoke_aks`: each
smoke-<x>.sh runs its own by default, so a lane joins a smoke run by declaring it
(`{"suite_groups": [...]}`, after `local_pkg`; a generated lane through its generator). `@smoke_snow`
is what runs against tabsdata on Snowflake: every lane the cloud clusters' smokes run (`@smoke_eks`,
`@smoke_gke` and `@smoke_aks` together), and none of `@smoke_km`'s own, whose systems are
containers on the machine that a server in Snowflake cannot reach. Run it with `--post-conn snow`
when its connections need their access approved.

`examples/demo/_live/local` is a demo of a project that keeps changing, all on local systems:
MySQL read by a cron publisher, a Postgres CDC stream, a Kafka stream whose messages change shape
(and its dead letters), local files in csv, parquet, avro and log lines read incrementally, a
publisher each, marts, an audit that fails every fifth cycle and subscribers writing a file
format each. Its live step changes every source each minute until the run is killed:
`tdd xp one-shot --suite examples/demo/_live/local --name "" --keep` (project `live_local_1`);
`--skip-tags live` loads it and stops, `LIVE_CYCLES=N` stops after N cycles.

## How a lane checks what it ran

An API lane is an area: the checks of a few case modules over the frames they share.

- `<area>_pub` publishes every input table (`DataGenSrc`), to collection `src`.
- `<area>_ops_<g>` transformers, one per 30 checks, write a table per check to `ops`, and
  `<area>_errors_<g>`: the checks whose operation raised.
- `<area>_verify` reads them all and writes `<area>_verdict`, a row per check -- `name`,
  `source`, `status`, `detail` -- and never raises, so one wrong result hides no other.
- The `verdict` step (tagged `check`) reads the verdict through tdk and fails the lane on a
  `failed`, `error` or `fixed` row, or on a check that wrote no row.

So a lane is a handful of function runs however many checks it makes. A check's expectation is
the operation re-run in polars, or a frame written out (`expected=frame({...})`) where the check
pins semantics that a polars upgrade could move: windows, conditionals, aggregations. A known
divergence is `Check(..., known="why")`: it passes while it diverges and fails once it matches.

Where there is no frame to compare with -- polars has no `grok` -- a check states what must hold
of its result instead: `Check(name, op, holds(has_columns(...), row(...), nulls(...)))`
(`lib/xpharness/asserts.py`). An area whose cases read files (`TFCase(..., reads={table: path})`)
publishes with a `LocalFileSrc` reading them as LOG lines from the file domain its `areas.py`
names (`SOURCE_DOMAIN`), and judges by assertions only: its frames are the offline stand-in for
the files. `api/grok` reads the world model's staged CSV that way.

A data-quality area's cases are `DQCase`s (`lib/xpharness/dq.py`): an action the server applies,
`on_tables=[DataQuality(...)]`, and the tables it must yield, written out and held to the engine
offline. Its transformers pass the inputs through carrying ten cases' actions each, and its verdict
has a row per table the actions yield.

A SQL connector's lanes are generated (`container-connectors/gen.py write|check`). Its source
lane reads the world seed every way the connector offers -- whole tables, a watermark-paged
query run three times, a query matching nothing, `transactional=False`, the source metadata kept
and dropped -- and `<c>_verify` judges what was published (`lib/xpharness/sqlsource.py`); a check
step then compares each table's rows and totals with the database's own. Its destination lane
writes the same rows twice through `append`, `replace` and a subscriber returning None, and its
check step reads the tables back from the database: twice, once, absent. Both reach the database
through the domain's descriptor (`lib/xpharness/systems.py`, `conncheck.py`); a setup step drops
the destination tables first, so a lane holds however often it runs. The same generator writes
MongoDB's destination (an upsert by id as well, read back with pymongo) and ClickHouse's and
StarRocks' (a lane per staging store: s3, az, gcs; StarRocks' tables made by the setup step, as it
creates none on write). A bulk source -- one that has its system export each query as parquet into a staging store:
ClickHouse and StarRocks (a lane per staging store), BigQuery, Snowflake, Redshift (provisioned
and serverless) and Databricks (`cloud-connectors/<c>_source.json`) -- has a lane from the same
generator over the `employees` model, the one every such system seeds: the source lane's reads,
plus a query naming `:td_snapshot_time` in the system's own as-of form and one whose binds the
connector writes into the query, a hostile string among them (`lib/xpharness/bulksource.py`).
Its paged read is two queries in one publisher, each carrying a value of its own. A second
collection, `named`, reads a table by its qualified names, in part and in full, its names written
into the function's file (`functions/<c>_named.py`); in the lanes of `MINIMAL` its connection,
`connections/<kind>_min.yaml`, leaves out the optional fields those names replace.
The warehouses' connections differ between the lanes on purpose, so that each way to fill a field
runs somewhere: `conn_cfg` is set in the `_s3` templates of Snowflake, Databricks and ClickHouse, in
Redshift's `_provisioned` and in BigQuery's; `databricks_bulk_{in,out}_s3.yaml` name the warehouse
in `warehouse` and the volume in full, the others in the deprecated `warehouse_id` and by its own
name; `redshift_bulk_in_serverless.yaml` leaves `port` and `schema` to their defaults.
They join the smoke groups their neighbours do, so a smoke needs a server with the bulk sources
(OS-6785 to OS-6790).
Snowflake and Databricks can stage in a cloud location of the connection's, a second domain (D1).
A Snowflake bulk source always does, so it has no lane without one: `snowflake_source_{s3,az}.json`;
a Databricks one exports into the domain's managed volume in `databricks_source.json` and in every
other suite with one (`databricks.json`, `medallion/m1`, the `examples/databricks_src_*`), and to S3
in `databricks_source_s3.json`, all from the generator (`WAREHOUSE_STAGINGS`). Their destinations can
too, instead of the warehouse's own store (a stage, a volume): `cloud-connectors/snowflake_{s3,az}.json`
and `databricks_s3.json`, the same functions and checks as `snowflake.json` and `databricks.json`.
The Databricks S3 lanes name the domain's external volume and the S3 bucket it is over, which the
`databricks` system gives a domain when it is created with an external location (`EXTERNAL_VOLUME`, `EXTERNAL_LOCATION`; DT-517, whose `STAGING.md` says
how the workspace is given one), inside the bucket of the `s3` system (OS-6860 to OS-6863).
`localfile` writes every format and reads each file back through the
connector, and its check step reads the files on disk (`filecheck.py`); `datagen` holds the dev
source to its contract: slots, None, chunks.

## Adding to an area

Write the case module under the dir's `functions/` (`CASE = TFCase(inputs, checks)`, see
`lib/xpharness/cases.py`), list it in the dir's `areas.py`, then, with a Python that has tabsdata:

```bash
python xp-tool/suites/lib/xpharness/gen.py write xp-tool/suites/api/tableframe
python xp-tool/suites/lib/xpharness/gen.py check xp-tool/suites/api/tableframe [AREA...]
```

`write` makes each area's wiring (`functions/area_<area>.py`: tdk finds a function by its `def`
and checks its arity, so signatures are written out) and its suite (`<area>.json`). `check` fails
on a file `write` would change, and runs every area offline, printing what its verdict would hold
against.
