<!--
Copyright 2026 Tabsdata Inc.
-->

# xp

`tdd xp`: tabsdata-xp's `tdx-xp` ported -- run the example suites end to end against a tdkserver:
a suite is an ordered list of stages -- provision domains, create collections, register
functions, fire triggers, watch, run actions (change the data live, check what came out) --
that `run-suite` runs in order; `one-shot` creates a suite run, runs it and tears down, `bench`
times the phases, `--dry-run` prints the commands.

## Shape

- Toolset `xp`, its own; depends on `deps-xp` (pydantic, pyyaml, parquet-tools), `common-core`.
  Modules: `state`, `ids`, `reporter`, `models`, `suites`, `pointers`, `shell`, `conn`,
  `lanes`, `domains`, `project`, `actions`, `work`, `cycle`, and `scriptlib/tdd.py` -- the `tdd`
  module a python step imports, alone in its directory so that directory is all its PYTHONPATH
  gets. xp reaches `domain` and tdk through `tdd` and imports neither, so it shares no
  resolution with them.
- The tabsdata-xp `suites/` and `connections/` trees are **carried by** the package and are the
  default. They live at `<repo>/xp-tool/` (excluded from ruff), where they are read and edited,
  and a wheel build copies them in beside the module (`force-include`); an editable install
  copies nothing -- a link has no build step to hook -- so there `builtin_root()` finds them at
  the repo root instead, probing for `suites/` to tell the layouts apart. Same arrangement as
  the smoke scripts and the shell package's assets.
- **`xp-tool/suites/` is laid out by what the suites test** (`api/`, `executions/`,
  `container-connectors/<c>/`, ...); its README is the map. It was built beside the first tree
  as `suites2/`, a concern per PR, each checked live, and then replaced it: the first tree is
  `xp-tool/suites.old/`, which only `--suites-dir` selects and the wheel does not carry, and the
  smoke scripts' worker-logs stage runs `test/smoke` where it ran `test/test`. Its lanes share `lib/xpharness` as their
  `local_pkg` (so they need tdk 2.5): an API lane is a publisher, a transformer per 30 checks
  writing a table per check, and a verifier writing a verdict table, a row per check, which a
  `check` step reads and fails on -- a handful of function runs where `tableframe_api` ran three
  per file, and every failing check named rather than the first. Each area's wiring and suite
  are written by `lib/xpharness/gen.py`, signatures spelled out: tdk finds a function by its
  `def` and checks its arity, so they cannot be made at run time.

  The suites described below by their old path moved to: `tableframe_api/` ->
  `api/tableframe/`, `dataquality/` -> `api/data-quality/`, `register/` ->
  `api/pub-sub/register/`, `lifecycle/` and `regressions/` -> `executions/`, `cdc/`,
  `incremental/`, `schema-evolution/` -> `cross-cutting-connectors/`, `kafka/` ->
  `container-connectors/kafka/`, `medallion/` -> `medallion/m1/`, `grok/`, `showcase/`,
  `demo/`, `blogs-material/` -> `examples/`, `test/test` -> `test/smoke`. `customer360/` and
  `performance/` did not move: they are in `suites.old/` only.
- tabsdata-xp's `connectors` dir is split here into `container-connectors` (docker/local
  systems) and `cloud-connectors` (lanes needing a cloud store or warehouse: awsglue, az,
  bigquery, databricks, gcs, redshiftprovisioned, redshiftserverless, s3, snowflake). The awsglue lane writes Iceberg tables into its
  domain's Glue database -- append, replace, a function returning None, two tables from one
  function, a column added by `schema_evolution="update"` -- and, the connector only
  writing and tabsdata having no Glue source, `scripts/verify_awsglue.py` reads them back
  with pyiceberg over the domain descriptor's `CATALOG_DEFINITION` after each of three
  phases: the triggers, a second `caps_rows` (appended tables hold the rows twice, the
  replaced one once), `caps_evo_v2`. Its trigger steps pass `--wait`: the connector came
  with tdk 2.4, whose `fn trigger` in a machine run waits only when told to. **The Redshift
  connector is one connector on two systems, and its lanes split its settings so each runs
  once**: `redshiftprovisioned` writes in a transaction (a replace DELETEs), stamps a
  `watermark_column` and returns None, `redshiftserverless` writes with `transactional=False`
  (a replace TRUNCATEs) and two tables from one function; `scripts/verify_redshift.py` reads them
  back, as awsglue's check does, after the triggers and after a second `caps_rows`, and fails on
  anything left in the domain's staging prefix. Both run the twelve merge batches below, the
  provisioned lane with `redshift.merge_mode` at `"redshift"` (one MERGE, which does not tell an
  insert from an update) and the serverless one at `"sql"`: the plan never inserts a key that is
  there nor updates one that is not, so both must leave its rows. Every Redshift check reads as
  the system's administrator, whose credentials the domain descriptor carries: on a serverless
  workgroup the tables belong to `IAM:<name>`, the database user the access key maps to, which
  the domain's own user can neither read nor drop. The examples split the same way:
  `redshift_dest_modes` on the workgroup, `redshift_dest_evolution` on the cluster. The bigquery, databricks, redshift and snowflake lanes also drive
  `if_table_exists="merge"` through twelve CDC batches, `functions/_merge_plan.py` -- changes,
  an initial load over stale rows, a truncate, a load then a truncate mid-batch, a load of
  an empty table, and on targets of their own a load and a bare truncate as the first write;
  a load only ever as a batch's first row, where a CDC source puts it -- one publisher and
  one subscriber each onto the batch's target, triggered in turn from an actions stage, and
  after each `scripts/verify_merge.py` reads the target from the warehouse itself with the
  domain's descriptor and fails unless it holds exactly the plan's rows: a non-detached `tdk
  fn trigger` exits 0 when a run failed, so every batch leaves its target different, or
  creates it. clickhouse and starrocks are container-connectors although
  they stage through s3/az/gcs: the aks/eks/gke smoke runs take `cloud-connectors`, and those
  two are not to run there. `cdc` holds the CDC stream sources' suites, the scenarios a source
  must survive, one suite each -- from an empty database, an initial load, an initial load
  under churn whose transactions run `--trx-mode serial|interleaved|nested|mix`, a tracked
  table left quiet for several rollovers, every key shape, the publisher disabled and enabled
  three times -- written by `cdc/gen_suites.py` for each of postgrescdc, mysqlcdc and db2cdc
  (a `Source` each: its publishers, its connections -- one MySQL connection per collection that
  may run beside another, each attaching its own replica -- what its log carries and how its head start is checked). Every one changes a table its
  stream does not track (`employeescdc`'s `audit`). `kafka` holds every Kafka stream
  source suite over a redpanda domain -- the connector's variants, the two examples
  (`kafka_src`, `kafka_registry`, hand-written, so the examples generator never knew them)
  and the topic, partition and schema-change suites -- with their functions and
  `verify_kafka.py`. `performance` holds the CDC ingestion suites (`gen_suites.py`
  writes them: per source an initial load and a changes run over a million rows loaded
  before the stream starts, so it reads a backlog). `scripts/cdc_throughput.py` measures two
  figures off the worker log, both before the trigger (whose time, and the commit's, is
  latency the thresholds choose): READ, the rows the source yielded over the seconds the
  stream pipeline waited on it (its `Polled` lines), and END TO END, the rows written to
  the files from the plugin's start to the last file (each staged file's `Staged` line, a
  file with no rows left out, since every batch now stages its quiet tables too), with a
  steady rate over the files between the first and the last. It reads the whole log with
  `tdk worker logs --file`: printed, tdk under an agent gives a JSON tail. Both are the step's note,
  PARTIAL rather than failed when a stream is still short after the time-out. `kafka_json`
  is the Kafka source's, measured by the same script (the stream pipeline and ledger are
  every stream source's): ten million employees rows as
  JSON, forty passes of the domain's `modify-data --entity employees --size 2500` before the
  publisher is registered -- in passes, as one load builds every table of the model, ~12 rows
  for each employee sent. A type of their own so no connector run takes
  them, and meant to run one at a time. `mysql_airportdb` (hand-written, beside the
  generated ones) is a connector's capability surface at scale: mysql.json's, over an
  airportdb domain at size 1000, so one table crosses the SQL reader's 100K-row chunk; for
  it `performance/functions/` carries copies of the shared `caps_datagen.py` and
  `_srcmeta.py`. `performance/_volume/s3_booking_redshift` is one run over ~100 GB: a python
  step (`scripts/gen_booking_files.py`) writes 16 parquet files of airportdb `booking` rows
  (the file data plane's schema) into an s3 domain, each streamed to S3 a row group at a time
  by a process of its own, until its bytes reach its share -- `create-data` builds a load in
  memory, so a load this size cannot come from it, and the size, not a row count, is the
  target (~10 bytes a row with zstd, so ~10 billion rows); one publisher reads them all in
  one run, a transformer keeps every row and adds `fare_class`, and a subscriber replaces
  `booking_fare` on a serverless workgroup (managed storage; a provisioned cluster's disks a
  load this size can fill). The trigger is detached, the plan outlasting a gated trigger's
  wait, under a 4h monitor; `scripts/verify_booking_redshift.py` counts the rows and distinct
  ids in Redshift against the generator's manifest -- at billions of rows an aggregate is
  what can be read back. `performance/_volume/local_booking_file` is the same run with both
  ends local, tabsdata alone: the generator writes into an fs domain's folder (it tells the
  two apart by the descriptor's `BUCKET`), the transformer is the same one
  (`functions/_booking.py`), and the subscriber writes `booking_fare.parquet` into a second
  fs domain, whose footers `scripts/verify_booking_file.py` reads -- rows, columns,
  `booking_id`'s range from the row-group statistics. A local instance only, since a local
  file is the server's, and some 400 GB of disk: the input, the instance's two versions and
  the output. A `_` dir of its own, so neither `--suite performance` nor `ALL` takes them;
  `--suite performance/_volume` runs both side by side. The function pods need sizing for
  the s3 lane first. `lifecycle/orders` is a project's history in twelve runs, every kind
  of entry the UI shows: a `DataGenSrc` publisher hands each trigger the next run's rows
  and shapes them as that run's schema (a column added, a type changed, a column dropped),
  two runs publish an empty frame and one returns None, its DQ summary carries a trend over
  defects that move run by run, and an audit transformer -- in a collection of its own, so
  only its transaction stalls -- fails on two runs: the first plan is cancelled, the last
  left Stalled. `functions/_orders_plan.py` (standard library only) is the whole plan;
  `scripts/run_orders.py`, looped once per run, triggers without waiting and judges each
  plan by its function runs' statuses, as a failure is the point and the trigger's exit is
  not the verdict; no monitor stage, which a Stalled plan would fail.
  `dataquality/_trends/mysqlcdc_airportdb` (hand-written, with its function
  and `scripts/verify_dq_trends.py`) is the DQ summary's trend table over a live run: a
  mysqlcdc airportdb (xs) stream with an initial load, triggered once a minute
  (`batch_min_secs=60`, `batch_max_secs=60` and no `batch_idle_secs`, so a batch is staged
  only when changes wait), a transformer classifying airport and passenger with six
  classifiers and `Summary(trends=Trends(...))`, and weather with five
  `ScaleCategorizer`s, one per scale, and a plain `Summary()` (a trend folds boolean
  classifiers only, and is off by default), 30 minutes of `modify-data` at ~1800 rows a
  minute -- whose inserts carry a defect per classifier at a share each run's seed sets,
  and readings around centres it sets with a share out of range (common-systems' design
  doc), so every pass rate and histogram moves every run -- and a check that every CDC
  version holds changes and they come about a minute apart, that at least five classifiers
  move from every run to the next and the trend's run, week, month and folded rows add up
  to the summaries, and that at least five categorizers' histograms add up, move from
  every version to the next and see both ends of their scale. `dataquality/_trends/datagen_scale_samples` (with
  `functions/scale_plan.py`, `functions/dq_scale_samples.py` and
  `scripts/verify_dq_scale_samples.py`) shows every scale and boolean trends with no system
  at all: `scale_samples_spec.md`'s 22 columns, one relation family each, from `DataGenSrc`
  publishers -- ten of five tables, 9 with no data quality, 9 with boolean classifiers, 12
  with scale categorizers, 20 with both, one function's tables carrying all five scale types
  each -- triggered 100 times through a tick table, a pass every 30s or its plan's time if
  longer (two plans of one `DataGenSrc` publisher never overlap), 1000 rows a trigger
  (`chunk_size`). The data is made, not drawn: per column the defects each trigger holds
  are counts its profile sets -- smooth for a table, jumpy for some columns in every family
  -- changing every trigger, so the check knows every run's tallies exactly. The plan is
  standard library only, so the functions build from it and the check reads it. Both are in
  a `_` directory of their own, which a suite dir's fan-out passes by:
  a bare `--suite dataquality` -- what the smoke runs take, on clusters with no mysqlcdc --
  stays the quick, self-contained lanes. `blogs-material` holds suites written for blog posts: a function file is the code a
  post shows, and the suite proves it runs; each in a `_` dir, so no `ALL` runs one.
  `blogs-material/_dataqualitytrends/salesforce-dq-trends`
  (with `functions/sf_leads_plan.py`, `functions/dq_salesforce_leads.py` and
  `scripts/verify_dq_salesforce.py`) is a publisher of a Salesforce Lead Lifetime report, a
  `DataGenSrc` standing in for `SalesforceReportSrc` -- 1000 leads named as the report API
  names its columns, 100 a trigger, ten triggers 30s apart, at most 30 rows of a run with an
  issue. The data quality is split the way a team would split it: ingest on the publisher's
  table -- ten boolean classifiers with named verdicts (`email_valid`, ...) whose failures
  improve, hold steady or go up and down, and the summary's trend -- and business on a
  transformer's, in a collection of its own (a source collection takes no transformer): two
  categorizers, open leads' days in status in 30-day buckets and the rating distribution,
  over columns the transformer adds, since a categorizer bins numbers. The function file
  spells every pattern, picklist, range and scale out literally, to read as an example; the
  plan holds the same values to make the data, and the check, holding every run's tallies and
  buckets to the plan's, catches a drift between them. `functions/dq_salesforce_leads_report.py`
  is the same publisher over `SalesforceReportSrc`, for the post, registered by no suite. The
  check imports `dataquality/_trends/scripts/verify_dq_trends.py` across the tree rather than
  carrying a copy. `schema-evolution` (written by its `gen_suites.py`) holds every table
  destination -- postgres, mysql, mssql, oracle, db2, clickhouse, starrocks, databricks,
  snowflake, bigquery, awsglue, one lane each, and redshift on two -- to the `schema_evolution` policy: the cases of
  tabsdata-os' shared schema policy itests (strict refuses a new column or a wider type,
  yet takes a wider integer whose values fit a 32-bit column, update adds and widens, a column the batch lacks is NULL, a merge keeps it), in
  `functions/_evo_plan.py`, standard library only, so the publishers, the generated
  subscribers and the check share it. Every case owns a table and is written in two phases
  of non-detached triggers -- seeds, then the frame under test, the writes that may fail
  last, each refused write on a publisher of its own so it shares no transaction with one
  that must succeed. tdk's trigger exits non-zero when a run of its plan failed, so those
  publishers are triggered by `verify_evo.py --trigger`, which judges by `tdk worker list`
  instead (each subscriber ran to the end; only one that may fail failed) -- and after each `scripts/verify_evo.py` reads every table from the
  database itself (SQLAlchemy over the descriptor's URI, or the warehouse's client), and
  after phase 2 also each refused write's worker log for `SQL_COMMON_10`: a table left
  alone because its subscriber never ran is not a refusal. A setup step drops the lane's
  tables first, and creates StarRocks' (it cannot create its target). No monitor stage:
  the refused writes fail their transactions on purpose. BigQuery's and Snowflake's append
  cases run under both engines, side by side. Redshift's two lanes split the cases
  (`Destination.only`): strict on the provisioned cluster, update on the serverless workgroup.
  Redshift alters no type but a VARCHAR's length, so its `update_wider_type` is refused
  (`Destination.widens`, the case's `widening`) and leaves the table as seeded. A directory of its own for now, outside the
  connector type dirs the smoke runs take. `regressions` holds a suite per server bug that only
  a run shows, each failing on a server without the fix.
  `regressions/subscriber_committed_dependencies_execution` (OS-5796, a subscriber starts only on committed
  data): a `DataGenSrc` publisher feeds two transformers of one collection, so one
  transaction -- one ends at once, the other sleeps 120s -- and a `TrashDest` subscriber in a
  collection of its own reads only the fast one's table, Done two minutes before its
  transaction can commit. `scripts/verify_subscriber_committed_dependencies_execution.py` reads the workers' times
  (`tdk worker list`) after the monitor: the scenario happened (one Done worker each, the
  transformers in one Committed transaction, their ends 60s or more apart, or a subscriber
  that did not wait would look like one that did) and the subscriber's worker started after
  the slow transformer's ended. The server keeps no commit time -- a transaction's
  `ended_on` is its last run's -- so that order, with the transaction Committed, is what
  can be observed. Rejected: looking for the subscriber's worker while the slow transformer
  still runs (a check racing the run it checks).
  `regressions/cancelled_run_new_versions` (OS-6010, a cancelled run's `@NEW` versions go to
  the function's next run): a `DataGenSrc` publisher with `chunk_size=1` writes one row per run,
  its id the run's number, so each version says which run wrote it; a transformer that never
  runs on its own (`TablesTrigger(tables=[])`) reads it at `@NEW`, sleeps 60s and writes the ids
  it was handed. The actions run v1, R1, v2, R2, v3, R3, each trigger waited for, and
  `scripts/cancel_run.py` triggers R2 without waiting and cancels its plan once the run reads
  Running -- it fails if the run is past Running first, since a cancel that missed proves nothing.
  `scripts/verify_cancelled_run_new_versions.py` checks the premise (the publisher's versions
  [1], [2], [3]; R2 Canceled) and then the reader's committed versions: R1's [1] and R3's [2, 3].
  Without the fix the cutoff was R2, and R3 got [3]. The reader triggers by hand rather than
  on the publisher's versions so the suite, not the scheduler, orders the runs; it sleeps on every
  run because a TableFrame offers no eager read to sleep on R2 alone. `incremental` holds the file sources'
  `incremental` setting to what it documents, a lane per connector (`localfile`, `s3`, `az`,
  `gcs`, on the `fs`, `s3`, `azureblob` and `gcs` systems; a directory of its own, so no
  connector run takes it, and `--suite incremental` runs the four side by side). The lanes
  differ only in the source class, the system and the connection template. The setting says what a run that takes
  no file hands the function for a path: `True`, one empty frame with the columns of the last
  run that had data, or nothing when none had; `False`, nothing, ever. Eight publishers,
  `<scenario>_<mode>` -- no file then none (`nn`), none then a file (`nf`), a file then no new
  one (`fn`), a file then a new one (`ff`); `inc` (`True`) and `rep` (`False`) -- read
  `parquet/accounts_*.parquet` of a domain holding the `employeescdc` model and no data, all
  from one `initial_last_modified`, so "no file" is an empty folder on a first run and nothing
  new on a second. The actions stage is the timeline, every trigger waited for and every
  publisher triggered exactly twice: `nn` and `nf`, `nn` again, `create-data` (the first
  file), `nf`, `fn` and `ff`, `fn` again, `modify-data --entity accounts --ops Insert` (the
  second), `ff`. Each publisher writes `<name>_seen` (one row a run: the frames it was handed
  and their columns -- `functions/_incremental.py`, shared by the four) and
  `<name>_data` (the frames concatenated, `None` for none), and
  `scripts/verify_incremental.py` reads both, a version a run: a run with a file holds exactly
  the rows the `--emit-ops` trail says that file has; a quiet `inc` run after data is a new
  version with no rows and the earlier schema; a quiet `rep` run changed no data and still
  reads as the earlier version; a quiet run before any data holds none, whatever the setting.
  `employeescdc` because `world`, which the other localfile suites read, takes no
  `modify-data`, and a domain needs `create-data` before it takes one: the seed is the first
  file. Staged by the domain's data plane rather than by a file written into the folder, so
  every lane stages the same way. `--suite <type>/<name>|<type>` selects under them or under `--suites-dir DIR`; `export-suites --dir DIR` copies them out.
- `customer360/01_medallion` is a medallion over two sources that join: the `finance` model streamed
  from MySQL by CDC (`mysqlcdc`, size 10) and the `revops` model's files in S3, keyed on the
  Salesforce account id. A directory of its own, so no connector or demo run takes it. One
  functions file per layer (`sources`, `bronze`, `silver`, `gold`, `to_snowflake` -- not
  `snowflake.py`, which shadows the connector's `snowflake` package on the function's path),
  helpers in `_logic.py`; several tables share a transformer, so fewer workers run per cascade.
  Gold is five dimensions (`dim_customer` joins a finance customer to its Salesforce account),
  four facts and two marts, each replaced in Snowflake under an upper-case name.
  - **The stream is registered first and disabled**, so its tables exist for the transformers
    registered after it, and enabled (`tdk fn enable`) once they all are, so its initial load
    (`start_from="full"`) cascades through every layer.
  - **A run with nothing new**: every run writes a version of each output, and a `None` one
    stands for the previous version, which an `@NEW` reader receives again. So a batch table
    (bronze, usage silver), read at `@NEW`, gets an empty frame with its columns, and a state
    table (SCD raw and silver, gold), read at `@HEAD`, gets its state again. The SCD
    change-detect replaces both `<t>_valid_raw` and `<t>_expired_raw` (the whole closed
    history), so the cleanse reads both at `@HEAD` and the Type 2 dimensions are rebuilt from
    `<t>_expired_silver` and `<t>_valid_silver` with no prior history added.
  - **Snapshot files are diffed, not reloaded**: the S3 publisher reads only the files written
    since its last run (`initial_last_modified`, `incremental` at its default). A path that
    took no file hands an empty frame of its last columns: usage publishes it (no new day) and
    a snapshot table gets `None`, since the previous snapshot is still the state. The snapshot
    bronze diffs `@HEAD` against the snapshot it diffed last, kept in `<t>_snapshot`, not
    against `@HEAD^`: the `None` version still starts it, and the diff is then empty, where
    `@HEAD^`/`@HEAD` would be the pair of the run before and repeat its rows.
  - **Gold and Snowflake are registered after both sources have loaded**
    (`scripts/wait_loaded.py` waits for silver tables and an idle project): a function run
    before then gets no table for the source still loading, and a Snowflake subscriber handed
    none fails its transaction (2.4 needs a frame for every table a destination writes, which
    is also why there is one subscriber per table). The finance side of gold runs only on a
    CDC flush, so one finance change follows, then a revops run with no new file rebuilds the
    rest over it.
  - **Then it keeps changing, for 24 hours** (tag `live`): every minute two update sets on the
    current subscriptions and payment methods and two insert sets of the events those left and
    new cards, through the stream; every ten minutes a revops `modify-data` (new snapshot files,
    the next usage day) and a detached trigger of the S3 publisher. A final monitor fails the
    run on any transaction that failed meanwhile. `--skip-tags live` loads and stops; a
    `--suite ALL` run takes the suite, so it wants `--skip-tags live` too.
- `customer360/02_medallion_per_table` is `01_medallion` with one transformer per table: a function
  holds several tables only when they meet in it (a join; an SCD2's valid and expired sides, one
  fold). The finance bronze is six functions (`bronze_split.py`) and silver a change-detect and
  a cleanse per entity (`silver_split.py`), 28 functions before gold where medallion has 13;
  the rest is medallion's own files, already one per table. The same tables, stages and live
  changes, for 5 hours instead of 24 (300 MySQL minutes, 30 S3 drops), so the two compare a
  cascade of a few wide workers with one of many narrow ones.
- `customer360/03_medallion_sparse_redeploy` is `02_medallion_per_table` with a live part of two halves
  per cycle (27 cycles, about 5 hours), each settling 5 minutes. A full half changes both sources;
  a partial one changes only payment methods and adds a usage day, so subscriptions, events,
  accounts and opportunities get no data every other version (the CDC flush is two minutes at
  most, so the halves stay apart). After each half every function outside the sources is
  re-registered with `--update` (`scripts/toggle_comments.py`): after the full half from a copy
  under the scratch dir whose decorated bodies start with a comment line, after the partial one
  from the suite's own files. A comment is the only difference -- the copy parses to the same
  tree -- so each update is a new function version that computes the same thing, crossed by
  live data. Publishers are not updated: updating the stream publisher restarts the stream.
- `customer360/04_medallion_data_quality` is `03_medallion_sparse_redeploy` with data quality on the
  first silver step of subscriptions and accounts (`functions/silver_dq.py`, the same SCD2
  change-detects with an `on_tables` `DataQuality`): classifiers over the open versions each
  writes and `Summary(trends=Trends())`, so `<t>_valid_raw_dq_summary` and its `_trends` follow
  the full and partial halves. The checks keep to strings, integers and presence: the amounts are
  decimals, and the classifiers skip a column of a type they do not read (`on_wrong_type`
  defaults to `ignore`) rather than fail. A `check` step waits for the four tables after the load.
- `customer360/05_medallion_model_publish` is `04_medallion_data_quality` with the gold model
  delivered by one subscriber (`functions/to_snowflake_model.py::publish_customer360_model`)
  instead of eleven: the dimensions, facts and marts are one model a reader wants from the same
  version, so one function writes all of them on one connection whenever any changes. A
  subscriber hands the destination a frame for every table or `None` for all (all `None` skips
  the write; some `None` fails the transaction), so until every gold table exists, or when a
  plan hands one over as `None`, it writes nothing and the warehouse keeps the last complete
  model. The Snowflake connector truncates and copies the tables one after another with no
  transaction around them, so the write is one function, not one atomic commit.
- The customer360 suites are numbered `01`-`05` in the order they build on each other; with
  `--name acme` their projects are `acme_01_medallion_1` ... `acme_05_medallion_model_publish_1`,
  and 04, the full demo, names its own: `acme_customer360_1` (`{"project": "customer360"}`;
  with `--name ""`, `customer360_1`). Their sources, destination and domains carry
  business names: collections `billing` (the MySQL CDC stream, `stream_billing_changes`, its
  tables `billing_<entity>`), `crm_and_usage` (the S3 files, `load_crm_and_usage_files`:
  `crm_accounts`, `crm_opportunities`, `product_usage_daily`) and `analytics_warehouse` (one
  `publish_<table>` subscriber per gold table, or 05's `publish_customer360_model`); domains `<XP_ID>_billing`, `_crm` and
  `_warehouse`. The data models stay `finance` and `revops`.
- No `bin-reqs`: xp reaches tdk and tdkserver only through `tdd tdk`/`tdd tdkserver`,
  and those launchers declare the binaries themselves -- the requirement belongs to the
  command that runs the program. Pointers under `<tdd_dir>/data/xp`; a scratch dir per run
  under `<temp>/tdd-xp/`.
- Verbs: `list-suites`/`list-systems`/`export-suites`; `create-instance`; `run-suite` (the
  stages in order); the phase verbs `create-domains`, `create-project`, `run-triggers`,
  `monitor-project`, `run-actions`, each over every stage of its kind, and the matching
  `destroy-domains`/`destroy-project`/`destroy-instance`; `enable-function`/`disable-function`;
  `list-instances` and `list-projects` over the pointer store; `one-shot` and `bench` over the
  whole cycle. The phase verbs stay so a failed run can be finished or taken apart by hand;
  `run-suite` is safe to run again -- a domain or collection that exists is left alone, a
  function is registered with `--update`.

## How it works

- Talks to the server only through `tdd tdk` (`proc.tool_argv` -> `tdd-exe`), so xp needs neither
  tdk on its PATH nor tabsdata in its own toolset -- it needs a venv with tabsdata installed,
  the one the launcher picks and names (the last activated, managed by `tdd venv` or not). It
  provisions through `tdd domain create --manifest` (a domain-manifest stage) or the `tdd
  domain` calls a domains stage lists, and tears down with one `tdd domain destroy --manifest
  --format json`, parsing the batch events.
- `--profile NAME` is tdk's `--profile`: which connection the calls use, so two shells on one
  account each keep their own login. Absent, no option is passed and tdk uses its default
  connection. tdk attaches `--profile` to every command, not to the root group -- `tdk --profile
  P login` is refused, `tdk login --profile P` works -- so `shell.tdk_argv`, which builds every
  tdk argv, appends it last, past the verb; no call can miss it or misplace it; the verbs that reach tdk (`create-`/`destroy-`/`monitor-project`, `run-triggers`,
  `run-suite`, `enable-`/`disable-function`, `one-shot`, `bench`) take it and hand it to their fan-out children. The domain verbs never
  reach tdk and do not take it. **A step that calls tdk itself** (`tdd tdk fn disable`, a check
  script reading tables) writes `"--profile", "${td:profile}"` (or `--profile=${td:profile}`)
  in a tdd, exe or python step's options or params (a domain call refuses it, as it does any
  other `${td:...}`): the token is the run's profile name, and a run with none drops the
  option from the step's argv -- tdk refuses `--profile ""` (a name starts with a letter or
  digit) -- so the step reaches tdk's default connection, as xp's own calls do. Elsewhere in
  an argument the token is the empty string. `${td:...}`, not `${xp:...}`: it is tdk's
  setting, not the run's.
- `--post-conn SCRIPT` runs a script after each source or destination collection is created
  with its connection (`project.post_conn`, called from `create_collections` right after `tdk
  collection create`): the place to configure what a connection needs outside tabsdata -- a
  firewall rule or a private endpoint for the host it names. SCRIPT is a script of the scripts
  dir by its name without extension (`suites.script`): `SCRIPT.ps1` under PowerShell, run
  with `pwsh -NoLogo -NoProfile -NonInteractive -File`, and `SCRIPT.sh` under a POSIX shell,
  run with `sh` (`suites.script_argv`), so one name and one suite run on every platform, each
  script beside its twin. The shell family decides, not the OS, as for every shell file of
  tdd (`proc.shell_family`, the platform's own by default: PowerShell on Windows), so a pwsh
  session on macOS or Linux runs the `.ps1`. xp names the shell: no executable bit, no shebang,
  no file association, and never `powershell`, which is 5.1; `bin-reqs.<family>.txt` declares
  `sh` and `pwsh`, optional, as only `--post-conn` needs them. The scripts dir is `--scripts-dir DIR`, else the built-in `xp-tool/scripts/`,
  which sits beside `suites/` and `connections/`, is found the same way in both layouts
  (`builtin_root`) and is force-included into the wheel with them. A name with an extension,
  one that has no script of the family's kind there, one that leaves the dir, or one whose
  shell is not on PATH is refused before the run does anything (`body` resolves it first),
  not minutes later at the first connection. Built in: `snow`, `eks`, `gke`, `aks` and `km`,
  each a `.sh` and a `.ps1` twin (a test holds every name to having both); placeholders that
  read the document and do nothing,
  but `snow`, for a tabsdata Snowflake Native App instance: creating the connection made the
  app ask for the hosts its connector reaches, the specification `CON_<CONNECTION_ID>`, and
  `snow` approves its latest sequence when that one is pending -- what ee's `snowplow connect`
  does for every specification of the app, ported here without cargo-make, which is too slow
  to start once per connection. The connection's own specification, and its project's,
  `PRJ_<PROJECT_ID>`, when the project declares endpoints (its secrets'): the script runs
  concurrently with itself, so two runs of one project may approve the project's together,
  and an approval that fails while the specification then reads approved is taken as done.
  It runs `tdd admin snow` (the `adminsnowflake` system's administrator, or
  `TDD_SNOW_SYS`'s) through the `tdd-exe` of `TDD_DIR`, so it holds no credential itself; the
  app is `tabsdatax_app`, or `TDD_SNOW_APP`. An approval that returns is not taken on trust:
  each specification is read back until its latest sequence is approved, a newer sequence
  the app asked for meanwhile approved too, and one the app has yet to ask for is waited for
  when the connection (or the project) declares endpoints -- the document carries
  `endpoints` and `project_endpoints`, read with `tdk connection get` -- for
  `TDD_SNOW_WAIT` seconds (60, as Snowflake's API is slow), reading every `TDD_SNOW_POLL`
  (5). No specification for a connection declaring no endpoints, and an approved one, are
  success; a declined one, one still pending or not asked for when the wait runs out, or a
  CLI that fails, fails the step, after printing every sequence of the specification
  Snowflake holds (status, when requested and changed, hosts), the reason ending the
  script's last line, which is the one xp's summary shows. Then xp itself checks the
  instance's view: `verify_access` reads `tdk connection get` until every endpoint of the
  connection and of its project reads `approved` (or `unknown`, where the platform keeps no
  network accesses), for `ACCESS_WAIT_SECONDS` (60), failing the step with each endpoint's
  state and the connection's last read error. A plain `SHOW SPECIFICATIONS`,
  which needs no warehouse: the `adminsnowflake` system's warehouse is optional, and a pipe
  over it (`->>`, which let Snowflake pick the row) failed with `000606: No active warehouse
  selected` on an admin system without one. The CLI writes its JSON a field a line, so
  `snow.sh` picks the latest sequence with `awk`, needing no JSON tool, and `snow.ps1` reads
  it the same way, making the same calls with the same messages and exits. The tests
  run both kinds of each script wherever their shell is installed (`script_kind`: the `.sh`
  off Windows, the `.ps1` where `pwsh` is), so a Unix machine with `pwsh` checks the twins
  against each other. A `snow.ps1` on Windows finds `tdd-exe.exe` under the tdd dir's
  `Scripts\`; that one path has no test there, as its stand-in would have to be an `.exe`.
  The script reads one JSON document on stdin: `project`, `project_id`, `collection`,
  `collection_id`, `connection_id` and `connection`, the connection document as xp sent it. It is
  indented, a field a line, so a script that keeps or logs it leaves one a person can read.
  Stdin, not arguments or the environment: the document holds the connection's secrets, and
  both of those are readable by other processes. The ids are read back with `tdk collection
  get`, since `collection create` answers a short record without the project's and the
  connection's. Not run for a compute-only collection, for one that already existed (its
  connection was not created now) or under `--dry-run`. Collections are created several at
  once, so the script runs concurrently with itself. Its output goes to `run.log`, as every
  child's does; ids that cannot be read, a script that cannot be run, or a non-zero exit fail
  the step, with the script's last error line. The verbs that create collections take both
  options (`create-project`, `run-suite`, `one-shot`, `bench`) and hand them, the dir made
  absolute, to their fan-out children and to each one-shot of a batch; like every option,
  their defaults can live in `xp.toml`. Rejected: a path to any program (it was that first:
  the scripts are part of the tree, versioned with the suites they serve), Python scripts run
  under xp's interpreter (it was that next: a script is whatever a shell does), any executable
  run as it is (it was that then: Windows runs no shell script, and a suite naming one ran on
  Unix only), the
  ids as arguments
  with the connection in a file (a secret on disk to clean up), and a suite-level key (the
  network a connection needs opened is the environment's, not the suite's).
- **A domain-manifest stage is the batch**: `{"domain-manifest": {"emit_ops": FILE?, "domains":
  [{"name", "system", "model"?, "size"?, "defects"?, "emit"?}]}}` -- an object, not a list, for the setting
  beside its entries. xp writes the entries as a manifest (`domains-<n>.yaml`: `name`, `sys`,
  `name-in-system`, `model`, `size`, `defects`, `emit-ops`) and runs ONE `tdd domain create --manifest`, the
  toolkit's batch: every domain in parallel, heaviest backend first, chaining create ->
  create-model -> create-data, one step per domain. `size` is `create-data --size` itself, a
  positive integer (~N x 100 rows; default 1, and only with a `model`); `defects: true` is
  `create-data --defects` (data that fails data-quality checks, by a share that moves every run;
  only with a `model`). With `emit_ops`, each
  seeded domain whose `emit` is not false (default true) appends its seed's operations to a
  file of its own under the work dir -- two processes appending to one file with no lock can
  interleave, and on Windows an append is not atomic at all -- and once the batch is done xp appends those files to `emit_ops` in the
  order listed, so the trail does not depend on which domain finished first. A failed batch
  appends nothing. The built-in suites use it; the manifest's key is `emit-ops` because every
  manifest key mirrors a flag, the suite's `emit_ops` because every suite key is `_`.
- **A domains stage is `tdd domain` calls** -- `{"name", "command", "options"}`, run as
  `tdd domain <command> --domain <name> <options...>`: a domain's `create` (`--sys SYSTEM`), then
  what fills it (`create-model --model
  M`, `create-data --size N [--emit-ops FILE]`, any data verb). Each domain's calls run in the
  order written, the domains side by side (bounded by `$TDD_PARALLELISM`), one step per call; the
  first failure stops the rest at their next call. xp adds `--name-in-system` to a create itself
  (the domain's name in its system, see *Run identity and names*), so a suite may not;
  a domain's first call is its create, and a domain is created once. A domain whose create finds
  it already in the store is left alone, its other calls with it. It says what a manifest
  cannot -- any option, any data verb after the seed -- at the cost of the batch: each call is a
  child of its own, not heaviest first. Teardown, for both kinds, is one `destroy --manifest`
  over every created domain.
- **The project phase is fanned out except where order is meaning**: project -> groups ->
  collections in parallel -> functions **serial**, because registration order is what the
  dependency graph is built from -> triggers fired in batches gated by `detached` -> the
  transaction monitor. A gated trigger passes `--wait --timeout 1800`, and so does every
  suite step that triggers and then reads what the plan wrote (`--timeout 900` there): tdk
  waits by default only in an attended shell, so from an agent's (`CLAUDECODE`, `TDK_AGENT`)
  a bare trigger returns as soon as its plan starts. There tdk also caps every wait at
  `TDK_AGENT_MAX_WAIT` (100 s unless set) whatever its `--timeout`, so xp sets it to 1800,
  its longest, for itself and its steps, unless it is set already. A monitor that exits non-zero is started again every 5s: it only reads,
  and on a cluster the usual cause is the port-forward dropping for seconds, which used to fail
  every lane watching at that moment while their transactions ran on. The run fails once the
  monitor has kept failing for 120s; a watch that lasted 30s reached the server and restarts
  that clock. tdk's own monitor rides out a short outage too (tabsdata-os `live_monitor`); this
  covers the tdk versions that do not. Every other tdk call (`shell.run_tdk`) is sent again every
  2s, for up to 30s, while tdk fails without having connected (urllib3's "Failed to establish a
  new connection"): the request never left, so even a create is safe to repeat. A reset
  mid-request is not retried -- a create may have landed. **The whole watch ends at the monitor's `time_out`**, which
  a monitor stage must give (`{"monitor": {"time_out": "30m"}}`; `monitor-project` and
  `run-triggers --monitor` take `--time-out`): transactions still running then fail the run.
  `{"monitor": true}` -- a watch with no end, which is what a hung run looks like -- is refused;
  a suite with no monitor stage does not monitor. `run-triggers` (it was `run-project`) fires the
  triggers and nothing else.
- **A tdk listing is read whole** (`shell._every_page`). tdk 2.4 answers a list command with a
  page, `{"items", "truncated", "next", "order"}`, 100 rows by default, where earlier tdks
  answered the rows; every JSON read unwraps it and follows `--cursor` to the last page, so a
  caller gets the rows as before and all of them (a failed transaction past the first hundred
  still fails the run). A page that cannot be read makes the listing unreadable, never short.
  Found when every 2.4 run failed at once in `project_exists`, iterating the page's keys. 2.4
  also lists a transaction's or worker's status by name (`status_name`: `Stalled`) and no
  longer by code (`status`: `L`); `project.trx_state` reads either, or no 2.4 transaction
  would ever have counted as failed.
- `--secret-env` names the variable holding the domain crypto key (default `_TDD_CRYPTO_KEY`)
  and maps it into that name for the `tdd domain` children. In a connection template
  `$secret:D<n>__KEY` resolves from the backing domain's descriptor (the environment as a
  fallback) into an inline `secret:VALUE`, and the document is piped to `tdk collection create
  --conn-file -` -- a credential is never written to disk. `${D<n>__KEY}`, in a template or in a
  function's source, interpolates plain, for a value that is a name rather than a secret (the D0
  domain's in-system name, say).
- **A MySQL CDC connection's `server_id` is the run's, not the template's**
  (`conn.mysql_server_id`): a hash of `<project>/<collection>` in [2^24, 2^31). MySQL admits one
  replica per id across the whole server, and every stream publisher attaches one. The ids
  were fixed per template (512-1012), which kept the suites of one run apart but not two runs:
  a lane that fails keeps its project, so its streamer runs on, and the next run's stream on
  the same template disconnected it and was disconnected back (error 1236; the streamer exits
  75 and restarts, with a growing pause) -- neither saw a change, and every mysqlcdc lane of
  `--suite ALL` failed. The same project and collection always get the same id, so a stream
  disabled and enabled again reattaches as itself. The templates keep their numbers for use by
  hand. Rejected: an id per run counter (two xp processes would count alike); requiring the
  leftover projects to be destroyed first (one forgotten run breaks every later one).

## Run identity and names

- **A suite run has an `XP_ID`**, `xp_<USER>_<BUILD>_s<SS>_<YYYYMMDD>T<hhmmss>`: tabsdata-os's
  build identity (`$TD_BUILD_USER`, else the OS login; `$TD_BUILD_NUMBER`, else `0`), the
  process's slot and the second, UTC, the run began. Its **`XP_SHORT_ID`** is the same in 14
  characters, `<UUU><BB><SS>_<TTTTTT>` -- the user's first 3 characters, the build's last 2
  digits, the slot, the seconds since 2026-01-01Z in base 36, 6 wide (until 2094; fixed width,
  so names sort as the runs did) -- for the names a run leaves inside systems, whose
  identifiers are short (Postgres: 63 bytes). Lower case only: Postgres folds an unquoted name
  to lower case and DB2/Oracle/Snowflake to upper, so a mixed-case alphabet makes two seconds
  one name. Rejected: one base-62 character per field (`a` and `A` fold together),
  `(YYYY-2026)MMDDhhmmss` as one number in base 36 (7 characters from 2027). Runs one process
  starts are a second apart (`ids.new`), so a suite dir's lanes, each a run of its own, never
  share an ID. Processes started together keep apart by their **slot**, two base-36
  characters (1296 slots, `00` unless given): a one-shot over many suites starts each suite's
  child with `--id-slot <k>`, so children that draw the same second still differ. Slots are
  handed out within one invocation, so `ids.new` also reserves each ID: an empty file
  `<xp store>/ids/<XP_ID>`, created exclusively (atomic between processes on every OS), the
  next second taken when another holds it, kept a day. Found when two one-shots started in
  the same second numbered their children alike, and the run that tore down first removed
  the other's pointer. A name built
  from these IDs is taken by `tdd domain create --name-in-system` as given, never cut: one
  longer than the system takes fails before anything is written. run.log says both IDs at the
  run's start and end.
- **A suite is resolved for its run as it is read**: `${xp:name(x)}` is `<XP_ID>_x`, the domain
  in the tdd store, and `${xp:id}` / `${xp:short_id}` the IDs -- in every string of the suite,
  which is then plain values (a collection's `D0` must equal a domain's name, a string compare).
  The resolved suite is left as `suite.resolved.json` in the run's scratch dir. The domain's
  container in its system is the same name with `XP_SHORT_ID` for `XP_ID`
  (`tuc00_0e2aec_pgcdc`); a name written without `${xp:name(...)}` is **fixed** and used as
  written in both, for whoever wants that name. `tdd domain create` refuses a
  `--name-in-system` already in the system, so two runs drawing one name do not mix.
  `${xp:dir}` / `${xp:project}` are left for the run to fill in as it goes. Every built-in
  suite and every generator uses `${xp:name(...)}`.
- **A suite run is `--suite-run R`** (it was `--instance`): a pointer holding the run's IDs, by
  default named by its XP_ID, so it is always a file holding its XP_ID. An existing R is reused,
  its IDs with it -- how a failed run is finished a phase at a time; one of another suite is
  refused. **A lane's project is `<HEAD>_<LEAF>_<N>`** unless `--project P` names one:
  - HEAD is `xp_<USER>_<BUILD>_<YYYYMMDD>T<HHMM>`, the XP_ID to the minute without its slot;
    `--name N` makes it N, and `--name ""` drops it (`customer360_1`).
  - LEAF is the suite file's name (`suite.json` takes its dir's), or the `{"project": P}` it
    declares. Not its path: under the suites' tree the path put 9 lanes over the server's 94, and
    the same lane got another name from another selector. Two `source.json` lanes are apart by
    their counter; the **description** says which: the suite's path from its XP root, and when
    the run was launched, `suites/container-connectors/mysql/source.json (20261210T0047)`, its
    longest parts cut to end in `...` past the server's 200.
  - N counts from 1, reserved as XP_IDs are (an empty file created exclusively under
    `<xp store>/projects/`, atomic between processes on every OS), past every name a run holds
    and every project the server has, so the runs of one minute, or of one `--name` on
    different days, never draw the same. Destroying a project frees its name; a minute's
    reservations go a day later, as that minute cannot come round.

  The names are drawn **when the run is made, and kept in its pointers**: a reused suite run
  keeps its projects, as it keeps its IDs, and a group's lanes keep theirs (the group's own
  `<HEAD>_<dir>_<N>` is only the handle they are torn down by). A name over the server's 94
  stops the run before anything is made, its names given back: a lane must not be refused after
  the others made their domains. A group run under its own `--project P` names its lanes
  `P_<lane>`, checked the same way. XP_ID is in no entity name inside the project, which scopes
  them; the domains keep the XP_ID, so a second run of one name gets databases of its own. A
  project on the server that the run does not hold is refused unless `--force`, which deletes it
  and creates it again.
- **`--name N`** (`one-shot`, `create-instance`) is for a project people look at: a demo is
  `acme_customer360_1`, not `xp_tucu_0_20261210T0047_customer360_1`. A comma list or ALL hands N
  to every child. With `--project` it is refused, as two names for one thing. Not the pointer's
  name either (bench's `--name` is that): a pointer named N would be reused by the next run of N,
  of whatever suite.
- **A suite may name its project**: an entry `{"project": "customer360"}` -- no stage, as `seq`
  is none -- is its LEAF instead of its file's name. For a demo whose project should read as what
  it builds, not as the file it came from.

## Suite stages

A suite is an ordered **list of stages**, each an object holding one of `domain-manifest`,
`domains`, `collections`, `functions`, `triggers`, `monitor`, `actions` or `sentinel`, plus
`_`-prefixed annotations (`_comment`, `_copyright`; an object holding only those is a
comment). Kinds repeat, in any order the dependencies allow:

```
[
  {"domain-manifest": {"domains": [{"name": "${xp:name(pg)}", "system": "postgrescdc"}]}},
  {"actions": [{"background": {"name": "churn", "tags": ["live"], "actions": [...]}}]},
  {"collections": [...]},
  {"functions": [{"collection": "c", "functionpath": "...", "enabled": false}]},
  {"triggers": [...]},
  {"monitor": {"time_out": "30m"}},
  {"actions": [{"wait": {"name": "settle", "for": ["churn"]}}]},
  {"sentinel": [{"collection": "c", "table": "xp_sentinel_changes",
                 "wait_for_key": "done", "time_out": "10m"}]}
]
```

- **`run-suite` runs them in order**, one-shot through it: a domain-manifest stage is one batch,
  a domains stage runs its calls, the
  project is created before the first
  stage that talks to it, collections in parallel, functions serial, triggers in their gated
  batches, a monitor stage watches until the transactions finish. An actions stage's background
  blocks keep running through the stages after it -- the point of ordering: data changing
  while a collection is created or a stream publisher takes its initial snapshot -- and a later
  actions stage may wait for them; the suite's end waits for whatever still runs, and a stage
  that fails stops them. `live` and `execute`, the kinds `actions` replaced, are refused naming
  it.
- **Checked when the suite is read**, besides each kind's own checks: exactly one kind per
  stage, and nothing named from a *later* stage -- a collection's domains, a function's
  collection. A name defined nowhere is left to the stage that uses it.
  Stage numbers in messages count every entry of the list, comments included: the number a
  reader counts to in the file.
- **The older single object is refused**, naming the list it ran as
  (`[{"domains"}, {"collections"}, {"functions"}, {"triggers"}, {"monitor": {...}}]`). It is
  still *recognised* -- by `list-suites`, which marks it, and by a suite dir -- so an old file is a
  loud error rather than a lane silently missing. The built-in suites were converted to exactly
  the stages they ran (empty kinds dropped); `examples/gen_examples.py` writes its 49 in the
  list form. Rejected: keeping both forms -- two ways to write a suite, and the old one cannot
  express order.
- **The phase verbs take every stage of their kind** (`create-domains` all domains stages,
  `run-actions` all actions stages as one script); `bench` runs the phases in lockstep across its
  lanes and ignores the order. A suite dir under `run-suite` or one-shot is one lane per
  definition, each running its own stages -- lanes no longer move in lockstep.
- **A sentinel stage is a latch**: each entry holds until `wait_for_key` is in some version of
  `table` in `collection`, and fails the run once `time_out` has passed. The key is one
  `tdd domain sentinel-data --key` wrote at the source, which the functions carry through to a
  table of the project; the stage reads its `sentinel_key` column. Every committed version is
  read (`tdk table versions --max-result 0`, then `tdk table data --version V --sql ...` for the
  key), each once -- a stream publisher writes each flush as a version of its own, holding only
  that flush's rows, so the latest alone would miss a key flushed earlier. It polls every 5s;
  the entries run in turn, but a key that arrived while an earlier one was awaited is found on
  the first look. It is how a stage waits for data to have *arrived* rather than for a guessed
  pause. **The column is read as the table spells it**: DB2 upper-cases unquoted names, so its
  stream carries `SENTINEL_KEY`, and tdk's SQL (Polars) matches a column's case -- so the name
  comes from `tdk table schema` of the first readable version, matched case-insensitively, and
  is quoted in the query. Found on a real run, where every read of a DB2 table failed with
  "unable to find column" and the stage timed out saying "0 version(s) read": a version that
  cannot be read is retried, and the time-out now counts those and gives the last error. A
  table with no such column at all fails at once. It runs under `run-suite` (so one-shot); no phase verb takes it and `bench` ignores it.
- **A probing sentinel waits for a stream to attach** (`probe: {domain, every, emit_ops}`):
  until its key arrives, xp writes it into `domain` with `tdd domain sentinel-data` every
  `every`, each time as a new key, `<key>-<n>-<random>` -- a SQL backend refuses a key twice,
  and the random part keeps a rerun over the same domain clear of the first run's -- appended to
  the `emit_ops` trail like any change, and any one of them arriving is the key (`IN (...)`).
  A later sentinel on the same key in the lane (the same stream read by another collection)
  looks for the keys already written before it writes one. A stream from its tail sees only what
  is written after it attached, and nothing tells when that was: the CDC keys suites paused 30s,
  and on a busy instance the streamer started minutes later (registered 19:08, pod 19:11:54,
  replication slot 19:12:05 -- after the change and the sentinel), so nothing arrived and the
  sentinel timed out. A check from the tail pairs the trail from the first transaction the
  stream delivered, so probes written before the attach cost nothing. Rejected: a longer pause
  (still a guess, and slow every time); `tdk stream list` (tdk 2.3 only, and it reports the
  orchestrator's trigger worker, not the plugin's slot or binlog reader); waiting on the stream's
  own output (an attached stream publishes nothing until a change arrives).
- **A stream suite's waits allow for a full run**: the cdc sentinels and the kafka checks wait up
  to 20m (they were 5m). A wait ends when its key or message arrives, so the bound costs only a
  lane that fails. Under `--suite ALL` (about 100 lanes) a postgres stream that attached in 35s
  had its first flush triggered 45s later and committed 10.5 min after that, its function busy
  throughout, so every 5m wait over it failed. `kafka_multi_topic_live` waits 30m: its
  publisher's batches run one at a time, and its last pass committed 20m26s into the check.
  `kafka_triggers` checks that its control publisher stages nothing before its clock, so the
  clock went from 10 to 30 minutes (`batch_max_secs=1800`) when its checks went from 4m to 20m.
- **Durations** -- a sentinel's or monitor's `time_out`, a probe's `every`, a `sleep`'s or
  `timeout`'s `time` -- are `"<VALUE><UNIT>"` with unit `s`, `m` or `h` (`"90s"`, `"2m"`,
  `"1.5h"`), and nothing else: a bare number is refused when the suite is read, since nothing in
  it says what it counts.
- **A run has a working dir**, `<scratch>/work`, made on first use and kept with the scratch dir.
  A suite names it `${xp:dir}` -- in a domain call's options and an action's options or
  params -- and the run's project `${xp:project}`; they are
  replaced when the value is used (the dir is a run's; a suite is read before any run), and any
  other `${xp:...}` is refused when the suite is read, and so is an older spelling (`${XP_WORK_DIR}`, `${xp_name(x)}`, ...), naming the one it is now. `--emit-ops ${xp:dir}/ops.jsonl` on
  every data call, the seed's create-data included, is one trail of every operation a run
  applied, for a script to check against what came out the other end.
- **The CDC check**, `cdc/scripts/verify_cdc_ops.py`, a python step tagged
  `check`: the CDC stream's output against the trail, the snapshot as the state the operations
  before it leave, and the changes after it one by one in the same source transactions
  (cascades replayed before the snapshot; transactions paired by content, so one lost or extra is
  reported alone; what the database logs besides the trail -- the rows a cascade takes, an update
  that changed nothing -- is the suite's to say, `--cascades`/`--noops logged|unlogged`, with no
  default: a check that accepts either lets a stream drop what it should carry). Column names are
  compared without case -- db2 reports them upper-cased, the trail has the model's -- and the stream is
  read in commit order -- its `seg`, the commit position every source stamps (postgres' commit
  LSN, mysql's GTID sequence, db2's commit sequence), padded and compared as a string since
  db2's passes what jq's numbers hold -- and the trail is written in commit order too (`tdd
  domain modify-data` writes a `--trx-mode` run's transactions as they committed). Ordering by
  transaction id was right until transactions overlapped: a postgres xid is the order they
  began, and a nested run commits backwards. `--untracked ENTITY...` leaves out of the trail
  the tables the domain changes and the stream does not track, so a stream that carried one
  shows it as an operation nothing expected. Every change is checked by its whole row images -- the before-image all columns
  of the row as the trail left it, an update's row all columns after it -- since a table without
  a key is known to a stream by nothing less; an update that sets a key column moves the row to
  its new key. `--start initial-load|head|tail` says what precedes the changes: a snapshot, the
  seed replayed from the log's head (checked as a snapshot is), or nothing. The CDC suites all
  run over `employeescdc`, a model made for them: a primary key every update changes, a
  composite one, a table with only a unique index and one with no key at all -- and `audit`,
  a plain-keyed table every data command changes and no suite's stream tracks.
- **The Kafka suites and their check**, `kafka/kafka_*.json` over
  `kafka/functions/caps_kafka_topics.py`, checked by `kafka/scripts/verify_kafka.py` (a python step tagged
  `check`). A `KafkaStreamSrc` reads one topic string, which librdkafka subscribes to as a regex
  when it starts with `^`: that is how one publisher reads several topics. Its frames share one
  slot and say the pattern, not the topic, so the function routes each frame to its topic's table
  by its columns, the rest to a `kafka_unrouted` the check expects empty. The suites build their
  domain with a domains stage, for redpanda's `--up-to-partitions`/`--entity`/
  `--schema-changes`, and produce in a background loop while the publishers start. The check
  takes each table's messages from the trail, polls until every one has arrived exactly once --
  in its table or as a dead letter -- and fails at `--time-out`: separate publishers carry no
  ordering a sentinel could stand on. `T1+T2=E` is two publishers in one consumer group, where a
  rebalance may hand a partition over before its offsets were committed; `--allow-duplicates`
  counts those instead of failing on them. `--dead-entities` names the topics whose messages may
  be refused, so a message a publisher failed to decode is not counted as arrived. Every Kafka
  suite is checked: the connector's variants, the payload formats (`kafka_src`), the schema
  registry (`kafka_registry`), what stages a batch (`kafka_triggers`: bytes and rows within
  minutes, against a 10-minute clock a control publisher must not have run out), a publisher
  disabled and enabled (`kafka_pause_resume`, duplicates not allowed) and SASL credentials
  (`kafka_sasl`, on a `redpandasasl` system). The domain's data plane writes JSON only;
  `scripts/produce_events.py` writes the rest -- Avro without a header, Protobuf, Avro in the
  Confluent wire format through the registry -- and appends to the same trail.
- **`"enabled": false`** on a function registers it with `tdk fn register --disabled`: a stream
  publisher does not start until `enable-function --project P --collection C --function F`
  (tdk's `fn enable`); `disable-function` stops one. A group project is refused -- its lanes'
  functions are each their own.
- **Shared code is a `local_pkg`**: `{"local_pkg": "lib"}`, an entry beside a suite's stages,
  names one dir that every function registers with (`tdk fn register --local-pkg`) and that
  every python step has on its PYTHONPATH after the `tdd` module -- so the suites of a tree share
  one harness, and a check reads the plan its functions were built from, rather than each suite
  carrying a copy (`_harness.py`, `caps_datagen.py`) or a check importing across the tree. The
  dir is relative and found up from the suite's dir to its XP root, the first ancestor holding
  it, as `connections/` is: a tree keeps it at its top (`suites/lib/`). A function's own
  `"local_pkg"` overrides the suite's, found the same way. tdk takes one dir, outside the
  function's folder and with no module that folder also has, and refuses the rest itself; a
  local package is importable from tdk 2.5.0 (OS-6495; it was copied into the bundle and never
  put on the path), so a suite using one needs a 2.5 server. A `${KEY}` in it is refused: xp
  renders references only in a function's own files, into a copy, and the shared dir would
  reach the worker unrendered. It replaces the refusal xp had while tdk's option did nothing.

## Actions

An `actions` stage is a script: every actions stage of a suite is one, with one scope. An entry is
a one-key object, one of five steps or four blocks; each has a `name` (a letter, then letters,
digits, `_`, `-`; unique across the suite) and may have `tags`:

```
{"tdd":    {"name", "tool", "command", "options": [...], "continue_on_fail": false}}
{"exe":    {"name", "program", "params": [...], "continue_on_fail": false}}
{"python": {"name", "script", "params": [...], "reqs": ["polars==1.9.0"], "continue_on_fail": false}}
{"sleep":  {"name", "time": "<VALUE><UNIT>"}}
{"wait":   {"name", "for": [NAMES]}}
{"background": {"name", "actions": [...]}}
{"parallel":   {"name", "lanes": 0, "actions": [...]}}
{"loop":       {"name", "repeat": N, "actions": [...]}}
{"timeout":    {"name", "time": "<VALUE><UNIT>", "stop_on_timeout": true, "actions": [...]}}
```

- **`tdd` runs `tdd-exe TOOL COMMAND OPTIONS...`**, any of tdd's Python tools, the words as
  typed -- the developer's to get right. A shell tool (`venv`, `env`, `_tdd-env`) is refused when
  the suite is read: `tdd-exe` cannot reach a shell function. **`exe` runs any program on the
  PATH**; having it is the suite's business, nothing is declared. **`python` runs `uv run
  --no-project --with REQ... SCRIPT PARAMS...`** from the suite dir (the script a `.py` in it,
  checked when the suite is read), on exactly xp's own interpreter (`--managed-python --python
  <its base executable>`, uv's build of the repo's PYTHON, by path: with a venv active in the
  shell, a version alone lets `uv run` take that venv's interpreter), with `scriptlib/`'s `tdd` module on its PYTHONPATH -- `from
  tdd import tdd`, every tool one call away -- whatever the reqs make, since it is the standard
  library only. Its `listing()` is every row of a tdk listing: under an agent tdk cuts a listing
  to its document size (24 KiB) whatever `--max-result` says -- `datagen_scale_samples` saw 32 of
  a table's 100 data versions -- and gives the cursor that continues it, which `listing()`
  follows; a cut it cannot get past fails, never passing a part for the whole. Every check
  script lists through it. It replaced `tdd _xp-execute` and its one-off venvs: uv caches the environment a
  set of reqs makes, and PEP 723 inline metadata works too. A step gets `XP_WORK_DIR`,
  `XP_PROJECT`, `XP_ID`, `XP_SHORT_ID`, `XP_SUITE_RUN`, `XP_SUITE_DIR` and `tdd-exe` first on its
  PATH, and `_TDD_XP_VENV`, the `VIRTUAL_ENV` xp started under: `uv run --with` points
  `VIRTUAL_ENV` at the ephemeral env it made, which `tdd tdk` would take for the user's venv,
  so the module's `tdd()` puts it back for the tdd-exe it runs; a python step's stdout line `xp-note: <text>` (`tdd.note()`; the last wins) is in its
  step's note, deciding nothing. Rejected: a script that passes by printing, or a result file --
  an exit code is what every tool already speaks.
- **`background` starts its actions and the script goes on**; **`parallel`** runs them side by
  side, `lanes` at a time (0: all), and joins them at its end; **`loop`** runs them `repeat`
  times, each pass complete when everything it started has finished, so nothing outlives the
  loop that started it; **`timeout`** runs them for at most `time`, then fails the run
  (`stop_on_timeout`, the default) or goes on and leaves them running.
- **A wait reaches back, not in**: it names entries *before* it in its own list or an enclosing
  one -- an earlier actions stage's top level included, so a background block in one stage is
  waited for in a later one. A name inside another entry's block may not have started yet, or
  may start again; a block holding the wait would wait for itself; a sleep or wait holds nothing
  to wait for. Each pass of a loop has its own scope, so a name means that pass's run. **A
  bounded parallel holds no wait**: lanes waiting could starve the lanes they wait for. Rejected:
  waits reaching anywhere, which needs a rule for "which run of a block nested in a loop" and
  can deadlock.
- **Failures**: the first failure anywhere -- a step without `continue_on_fail` -- stops the
  script: what runs finishes its step (a change set is not killed half way), nothing new starts,
  and that failure is the run's. `continue_on_fail` reports it and goes on; the run fails at its
  end -- a check that fails is never a green run. **What still runs when the run ends** -- a
  timed-out block left running -- **is killed**: each step runs in a process group of its own
  (`start_new_session`), SIGTERM then, after 5s, SIGKILL; on Windows, in a job object
  (`proc.Job`, batch's too) that is terminated whole -- `terminate()` there ends one process,
  and a tool behind `tdd-exe`, which waits for it there, would live on. `--fail-fast` ends the
  other lanes the same way. A step so ended is said as ended, not failed.
- **Tags pick what runs**: an entry's tags are its own and every enclosing block's. `--tags A,B`
  runs the steps with A or B, `--skip-tags C,D` those with neither, both together those passing
  both; a block runs when a step inside it does, and only those; a wait on what does not run is
  met at once; `--no-actions` runs no actions stage (and takes no tags). `run-suite`, `one-shot`
  and `run-actions` take them; `--no-live` is gone. The built-in suites' former live stages are
  tagged `live` -- `--skip-tags live` is what `--no-live` was -- and their checks `check`.
- **Every step that runs something is one step of the run**, labelled with the blocks and passes
  it is under (`churn > churn-pass 7/20 > change`); its output goes to run.log as it comes, each
  line prefixed with that label, so steps side by side stay readable. A background block runs on
  a thread, not in a bounded pool: entries wait for one another, and a pool full of waiters
  would never run what they wait for.
- **`--dry-run` prints the script in order**: the commands, the pauses as `sleep N`, and where a
  block goes to the background, ends, runs side by side, is bounded or waited for as `#`
  comments. A shell rendering with subshells was the first version of the live script and was
  dropped with nested waits: a subshell cannot `wait` on a pid its parent started.
- **Where it runs is the suite's stage order.** A monitor stage sees what has started when it
  begins: a stream that buffers its changes needs a sentinel stage waiting for a key written
  after the last change. `run-actions --suite-run R` runs every actions stage as one script and
  nothing else, over a group's lanes too; `bench` does not run actions -- its phases are timings,
  and a script's pauses would be what they measured.

## Suites, lanes and pointers

A selector is `<type>/<name>` for one definition or `<type>` for a **directory**, which fans out
to one suite run and project per definition file in it -- a "swim lane".

**A directory's lanes are every definition beneath it**, at any depth (`suites.lane_files`):
`--suite api` runs `api/tableframe/window` and `api/grok/parse` side by side. Passed by: a
`_`-prefixed dir, run only when a selector names it or a dir under it -- for what must not run
with its neighbours (`performance/_volume`'s 100 GB, `dataquality/_trends`' mysqlcdc lane, which
the smoke clusters lack) -- and the dirs that hold a suite's code (`functions`, `scripts`, `lib`,
`connections`). Until suites nested, a dir's lanes were its own files and its subdirs were
selected by name only; the `_` dirs are the three that relied on it, so every selector and
`ALL` take the lanes they took before. Names follow the path:
- a suite's **label** is its path under the suites dir (the dir below the XP root, whatever its
  name), `api/tableframe/window`; a path under no XP root keeps its last two parts;
- its **token**, which heads its default project, is the label `_`-joined
  (`api_tableframe_window`), a trailing `suite` dropped as before;
- a **lane** of a dir is its path under that dir, `_`-joined (`pg_source` for
  `conn/pg/source.json`): every connector has a `source.json`, so the stem alone, which named
  lanes before, would make two lanes one pointer.
A project name is refused over 94 characters before anything is made (`check_project_names`,
and `claim_project` for one given by `--project`): a `ProjectName` takes 100, but creating
the project makes the role `<project>_admin`, a `RoleName` of 100 too, and the server refuses
the project for its role's name.
`ALL` is every top-level dir with a lane beneath it.

**A suite group selects one concern across the tree**, where a dir selects one place in it. A
suite declares its groups in an entry beside its stages, as `project` and `seq` are declared:
`{"suite_groups": ["incrementals", "formats"]}`, each name a lower-case letter, then lower-case
letters, digits, underscores or dashes. `--suite @incrementals` runs every lane in the tree that declares it,
`--suite cloud-connectors@formats` those under one dir; a `_` dir's lanes are passed by, as a
dir's fan-out passes them. A selection is a group run like a dir's: its path is `<dir>/@<group>`,
a path that names it, so its label is `cloud-connectors@formats`, its project token
`cloud_connectors_formats` and its lanes their paths under the dir. A group no lane declares
fails naming the groups there are; `list-suites` shows each suite's. A group selector whose name
is a suite dir or file (`@examples/grok`, `examples@grok`) fails offering that suite without the
`@`: dirs and groups are both selectors, so an `@` on a dir is the likely slip. For a connector's
incremental, format, schema-evolution and CDC suites, which live in the connector's own dir, and
run together across connectors by group. Rejected: a dir per concern beside the connector dirs
(a connector's suites split across the tree, and its code with them), and groups derived from
file names (a CDC connector has a suite per scenario, and a lane can belong to two concerns). A
selector holding `@` is always a group's, so a path with one is not taken as a path. A selector that resolves
to nothing names the suite it probably meant (`--suite s3` -> `cloud-connectors/s3`) rather than
only pointing at `list-suites`: the name alone is what a reader remembers, and it is exactly the
shape that stopped working when the connectors were split in two. Offered, never accepted -- a
bare name is unique today and need not stay so. Each lane is a normal
single-lane `xp` child run with `--format json`, so the parent aggregates their event streams
live under a running total (`TDD_PARALLELISM` bounds them). Their lines share one console, so
the parent sizes the columns for every lane before the first line: the suite column as the
longest lane's label (from each lane's suite run pointer), the lanes' own `[n/m]` as the widest,
and -- where a lane's steps and notes are known up front (`run-suite`, one-shot's: a
`LanePlan` per lane from `suite_steps`/`suite_notes`) -- `[N/M]` as the run's whole total from
its first line and the note column as the longest note. A phase with no plan (the teardowns)
counts a lane once it reports, its `[N/M]` width estimated as the lanes times the largest seen,
so it holds when lanes run one after another. Found when `TDD_PARALLELISM=1` over a suite dir
climbed the total lane by lane and every column shifted at 10. `--fail-fast` lets the first failure
kill the rest; without it every lane is attempted, and a multi-phase run records the lanes that
died against their phase, drops them from later phases and reports them once at the end. Children
nest their scratch under the parent's through `_TDD_XP_SCRATCH`, honoured only with the parent's
pid in `_TDD_XP_PARENT`, so a stale export is reported and ignored.

**Sequence groups** keep lanes that share something single-tenant apart, as pytest's `_seq`
groups do. A lane's groups are the names its suite lists in a `{"seq": ...}` element and every
system its domains are on whose type is **exclusive** (`tdd system list` reports it; Salesforce
is, since every domain of a system is the one org and a data load wipes the whole org, and so is
db2cdc, since every domain of a container is captured by its one asncap, which a large load or
another domain's churn stalls for all). The
dispatcher never runs two lanes of one group at once, handing a free slot to the next lane whose
groups are idle, so the rest of the suite keeps running beside them; a held-back lane says which
group it waits for. Each lane child also holds a lock file per group under the xp store
(`seq/<group>.lock`) for its whole run, so two separate runs on one machine take turns as well.
The parent hands a child its groups in `_TDD_XP_SEQ`, so the child does not read the system store
again. Found when `examples/salesforce_report` and `examples/salesforce_soql` ran together and
one's wipe deleted the Accounts the other's Opportunities were being loaded against. A run on
another machine against the same org is not covered.

`one-shot --suite` also takes a comma list of selectors or `ALL` -- every suite dir holding a
definition -- the same selector shape as `tdd system` / `tdd domain` (`batch.py`). Each selector is
a whole `one-shot` child of its own through the generic batch (`common.core.batch`), not a lane:
its own suite run, scratch dir and report, nothing nested under a parent's, so any one can be
re-run alone. They run **one at a time** unless `TDD_PARALLELISM` is set, unlike the batch's
default of 10: every child provisions domains on the same systems and the same instance, and a
pile-up there fails runs for no fault of their own. Each child's lines stream as `[SEL] line`;
`--fail-fast` (passed on, and starting no further selector), `--report` (the batch's JSON) and
Ctrl-C mean what they mean for the other batch verbs. `--suite-run` / `--project` name one run,
so a list refuses them, and every selector is resolved before the first child starts.
`list-suites` reports what `ALL` stands for as `dirs` (`suites.suite_dirs`, the one
definition of it), so the smoke scripts expand `--xp-suites ALL` the way xp does and keep a
stage and a named project per dir -- which a one-shot over many selectors would refuse.
It lists the selectors too, after the lanes, in two sections: the suite dirs, as
`selectable_dirs` -- every dir a `--suite` runs, at every level, with its lane count, a `_` dir
marked as run only when named -- then the suite groups, each declared `@group` with its lanes.
Two headings, not one: listed together as "groups", a dir read as one and was given an `@`. A tree that nests by concern (`cross-cutting-connectors/cdc`) is selected by
its dirs far more than by its files, and those were nowhere to be read but the tree itself.

The pointer store is `<tdd_dir>/data/xp/`: `i-<R>` for a suite run (a definition file is
recorded as its path, re-read live for the run, with the run's `xp_id` and `xp_short_id`; a
directory records one member pointer per lane, each a run of its own, plus a group pointer with
an ID of its own), `p-<P>` for a project naming its suite run or group -- so every later verb
needs only `--project`. The verbs keep their instance names (`create-instance`,
`list-instances`) until a pass that makes xp's commands consistent. `connections/` templates are found by walking up from the suite dir to the first
ancestor holding one, else the built-in ones.

## Progress, logs and the report

One **step** is one unit of a suite's work: a domain, the project, a collection group, a
collection, a function registration, a trigger, the monitor wait. A command declares how many it
is about to run and wraps each one, which times it and reports it *as it finishes* as an event
whose message is the progress line and whose fields carry the structured step -- which is exactly
what the lane dispatcher reads back. The detail (every command and its output) goes to
`<scratch>/run.log` and never to the console; failures alone also go to `<scratch>/errors.log`,
created on the first one, so its existence answers "did this run go wrong"; `report.json` is
written at the end and becomes the fields of the run's final `ok`/`error`. A monitor that finds
failed transactions saves each one's worker logs to `<scratch>/trx-logs/<trx>/<worker>.log`
before it fails, and names them in errors.log: a one-shot or smoke run destroys the instance
next, and the workers with it. It fetches per worker (`worker list --trx`, `worker logs
--worker`) because `trx logs` prompts for a pick when several ran. Every run gets one
scratch directory under `<temp>/tdd-xp/`, announced at startup and **never deleted** -- the
manifests it authored, the logs, the report, and one subdir per lane.

`list-systems --suite S` is the pre-flight: every system the suite's domains name, with its type
from `tdd system list`, `ok` or `MISSING`. One missing system fails it, so a run does not spend
minutes on a suite run whose lanes cannot provision.
