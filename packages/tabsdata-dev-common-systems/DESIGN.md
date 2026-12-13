<!--
Copyright 2026 Tabsdata Inc.
-->

# tabsdata-dev-common-systems

The system / domain family, ported from tabsdata-os devutils (`tdx-system`/`tdx-domain`): ~30
backends (docker-run and compose databases, object stores, warehouses, kafka, credential-only
services), encrypted descriptors, YAML manifests, a batch runner, deterministic data generation
with per-system DDL. The tools `system`, `domain` and `domain-sf` are thin entry points over it.

## Shape

- `dispatch.py`/`main.py` -- the CLI over the backend registry; `descriptor`, `crypto`,
  `manifest`, `store`, `naming`, `options`; `batch`, `console`, `datagen`, `sql_runner`.
- `systems/<slug>/backend.py` -- one backend each, plus `domain/` overrides and
  `models/<name>/*.ddl`; `models/<name>/` -- entities, generators, data files (parsed data:
  csv/ddl carry no header). `protocols.py` is the structural contract they satisfy: a command
  module gets one as `ctx.system` and calls those methods, so a new system is a class
  implementing the Protocol plus its command files.
- Shared bases under `systems/_common/` carry everything a family has in common, so a
  backend is only what differs -- see below.
- Ranges on pydantic, pyyaml, cryptography; joins only the toolsets whose tools depend on it.

## How it works

- **One data dir holds both stores**: `<data_dir>/system` and `<data_dir>/domain`, where
  `<data_dir>` is `--data-dir DIR` (every verb of both tools), else `$TDD_DATA_DIR`, else
  `<tdd_dir>/data`. The dispatcher applies the flag once, before anything reads the store, by
  setting `$TDD_DATA_DIR` (absolute) for the run (`store.use`): a verb reads both stores (a
  domain create loads its system, a system destroy scans its domains), the batch weighs targets
  from the store, and the children a batch or a toolset reroute spawns inherit the environment,
  so no read anywhere in the run sees another store. Rejected: a flag per store (`--sys-dir`,
  `--domain-dir`, as it was) -- half the verbs did not take one, and the reads no argument
  reached (the domain scan of a system destroy, a batch's weights) used the default regardless;
  threading the directory through as an argument, for the same reason.
- **`--domain-prefix P`** is on every domain verb. `dispatch._prefix_domains` rewrites what
  `--domain` names once, at entry (`n` -> `P_n`, `X*` -> `P_X*`); `ALL` stays, and the batch,
  `info`, `list`, `manifest` and `upgrade` keep only the `P_` domains, since only the store knows
  which those are. A create prefixes the name it makes; a manifest's entries are prefixed and a
  `--sync` reconciles only the `P_` domains. `cli.apply_prefix` leaves a `P_` name alone, so the
  flag reaching a batch child again (its passthrough, or a `domain.toml` default the dispatcher
  merges into every run) names the same domain. Option dests are the flags' own names
  (`domain_prefix`, `sys_prefix`, `data_dir`): a config default is passed back as `--<dest>`.
- Descriptors are encrypted with
  `_TDD_CRYPTO_KEY` (`tdd env set --crypto`; 1Password field `TD_BACKENDS_CRYPTO_KEY`).
  A shell still exporting the old name is told what to run.
- A backend names the toolset each plane needs (`sys_toolset`/`dom_toolset`); when a domain verb
  belongs to another toolset, `domain` re-dispatches through `tdd-exe` to `domain-sf`.
- A system's own config comes from `<SYSTEM>__<KEY>` variables (`S3__BUCKET`,
  `DRUID__ROUTER_PORT`); `secrets` loads them from 1Password.
- Every verb describes its own options once, and `config` reads that: a delegated verb through
  its command module's `add_arguments`, a common one through the parser builder its handler uses
  (`dispatch.common_parsers`). That is what keeps `config --show` and the config file from
  drifting from the CLI -- the ten verbs handled in `dispatch` had no table at all while their
  parsers were built inline.
- Output follows the guidelines through the `console` adapter; chatty verbs log to
  `<temp>/tdd-<tool>-<verb>-<name>-<stamp>.log`, which is also the failure log.
- `diagnostics.py`: what the database said, for that log. Every SQL failure path
  (`sql_runner`, the backends' `_run_admin`/`_query_admin`) attaches `db_failure()` to the
  `TdxError` -- SQLSTATE, the server's DETAIL/HINT/CONTEXT, the schema/table/constraint it
  named, the failing statement, the target with the password stripped. The one line a person
  reads is the driver's summary; the answer is almost always in what the summary dropped.
- The build identity `<user>_<build>` comes from `TD_BUILD_USER`/`TD_BUILD_NUMBER` (else
  login/0): a domain's external entity is `d_<user>_<build>_<domain>`, a docker-backed system's
  container (or compose project) `tdd_<user>_<build>_<system>` (`naming.docker_name`).
- Host ports: every system type owns a slot of 100 from 20000, by registry order (append-only);
  a create walks its slot for free ports, `--ports` pins them --
  [docs/ports.md](../../docs/ports.md).
- Docker containers are named from one constant (`DOCKER_CONTAINER_PREFIX`, `tdd`), which is what
  `clean-docker` matches -- every identity's, not only the current one's; `tdx2` survives only where it means the legacy descriptor format.

## File domains: what is staged, in which formats

Every file system (fs, s3/s3local, gcs/gcslocal, azureblob/azurebloblocal) stages through
`FileStore._stage_and_upload`, so a format is added once for all of them. A table is staged as
`<fmt>/<entity>_<stamp>.<fmt>` in each of `emit.FILE_FORMATS` -- csv, ndjson, parquet, avro,
xlsx: every format a tabsdata file source reads by extension -- and a log table in `log` alone.

- **Avro is written from the columns, not the frame** (`emit.avro_schema`, fastavro): polars
  writes neither a time column nor an all-null one, and its schema would be whatever it inferred.
  Each SQL type takes the Avro type arrow-avro (tabsdata's reader) maps back to the same Arrow
  type: `decimal` bytes at the column's precision and scale, `date`, `time-micros`,
  `local-timestamp-micros` (the models' times carry no zone). A nullable column -- and an `auto`
  one, which a model may leave to the database a file does not have -- is `["null", T]`.
- **xlsx is the frame's** (polars `write_excel`, xlsxwriter), one sheet with a header.
- **A table a format cannot hold is left out of it, and the run says so** (`emit.unwritable`):
  names Avro refuses (bronze's `@td.cdc.*` CDC table), more rows than a worksheet holds
  (1,048,575). Rejected: renaming the columns for Avro, which would make that file the one whose
  columns differ from the other four.
- **A log table is one with a column marked `log_line`**; its file is that column's values, one
  per line, LF and UTF-8 written as bytes. The other columns are what the line says and travel
  only in the `--emit-ops` trail, so a check compares what a parser made of the lines with what
  they were made from. The marker is on the `Column`, not the model: modify-data's and
  sentinel-data's tables are rebuilt from the changes' columns, and the sentinel table of a log
  model, which has no lines, is staged like any other. The `logs` model is two such files --
  an application log (a stack-trace continuation every 25th line, which matches no line
  pattern) and the combined access log, its month spelled from a table rather than the locale.
- **A snapshot entity's changes are its whole state** (`Entity.snapshot`: bronze's
  `brz_full_snapshot` and `brz_period_snapshot`). A file is what a reader sees, and a snapshot's
  file holds the state, so on a file domain such an entity takes the verbs it takes on SQL -- the
  others INSERT alone (`FileStore.change_verbs`) -- and a run stages, in place of the rows it
  inserted, what the model's `restage` returns: the state after the changes, one file; a period
  snapshot's new periods, one file each, the k-th stamped k ms after the first so the names sort
  in period order. A snapshot change is asked for with the verbs a SQL domain takes (`--ops Mix`,
  `Update`, `Delete`), not a verb of its own: the trail is then the same on both natures, and a
  check rebuilds the expected file from the earlier one and the run's I/U/D lines. The earlier
  files stay; a reader of the latest sees the state. The flag is the entity's, not a column's:
  the model, which knows the state, is what builds the file.

## The bronze model: every arrival pattern takes its changes

Seven tables, one per way a source delivers to a bronze layer (`models/bronze/`): full
snapshot, insert/update with a soft-delete flag, insert/update with deletes invisible, the
`@td.cdc.*` stream, append-only events, a period snapshot (`period_end DATE`, the state at each
month-end, three in the seed) and an application log (`brz_log_lines`, the `logs` model's line
builder, staged as `log/` lines). Every table carries `sim_counter`, the only enforced key; the
first five seed rows are unchanged from before the last two joined. The verbs each takes are what
its pattern means: full snapshot and no-delete I/U/D, soft delete I/U (a soft delete is an UPDATE
to `deleted = 1`, or a change row carrying it), the CDC stream, events, periods and the log I.
A system narrows them by its nature (`change_verbs`): a file domain INSERT but on a snapshot
(above), a topic INSERT.

- **A run continues the state the seed and the earlier runs left** (`Model.replays`). A CDC `u`
  needs a live key and its last image, a version a key that exists, a snapshot file the state:
  none of it is a function of the seed number, and the planner's runs need not have had one
  shape. So modify-data keeps each applied run's spec in the descriptor (`DomainInfo.changes`,
  a few fields each, cleared by every load), and `Model.prepare` rebuilds every table's state
  from the seed and those specs, planning each again (`PlanContext.replan`, with the same verb
  filter), before it plans the next. A dry run records nothing, so it plans what the next real
  run does. Rejected: the state itself in the meta (a full snapshot is the table), reading the
  last file back (four object stores to teach a read, and it says nothing about CDC's live
  keys), keys derived from the seed alone (an earlier run's deletions are unknowable without
  its shape).
- **What every change keeps**: an inserted `sim_counter` is 10,000,000 plus the table's insert
  count -- unique whatever seeds the runs had, past any seed below `--size 1000`; every
  inserted or updated `data_ts` is a second past the table's last (from 2025-01-01, after every
  seeded one; the log's `ts` one to four), so an incremental read past the last `data_ts` sees
  each change; a version names a key the table has, a new key is its tenant's next. An UPDATE or
  DELETE takes the planner's seeded index and moves to the nearest row still there (soft delete:
  of a key not deleted), so a run after one of another shape never names a row that is gone.
  The CDC stream keeps the seed's contract: `i` for a key not live, `u`/`d` for a live one with
  `old` its last `new`, a delete's row state in `new`; transactions of one to three rows,
  restarted per run. A period is one INSERT: every key still there at the next month-end, a
  tenth gone, three in ten changed, a tenth new, every row read then.
- **Defects on purpose, opt-in** (`create-data --defects`, kept as `DomainInfo.defects` until the
  next load, `defects: true` in a manifest). For a data-quality demo the data has to fail checks,
  and by a different share every run, so a trend moves. A model lists its `Defect`s -- each a
  share between a low and a high, a wave of its own period and phase plus a jitter -- and a
  `DefectBook` per entity: the load is run 0, then every run that changes the entity, where the
  planner adds one transaction (`Model.defect_changes`) that breaks or repairs rows until each
  defect holds that run's share. Only a row passing the check is broken, so a value the seed left
  out stays its own; an ordinary change that writes over a broken value takes it out of the book;
  a repair puts back what the row held. It replays like any run. finance breaks current
  subscriptions (an unknown currency or status, no payment method, no seats -- the DDL allows
  each); revops, accounts (no industry, revenue or country; a rating, type or headcount off its
  list). Opt-in, because the suites that do not check data quality read these models as clean.
  Rejected: a defect rate on every row a run touches (a run touches few, so the share would not
  move), and defects that only ever accumulate (a trend that only falls).
- **Times are text**, as `data_ts` always was: a SQL literal carries no fraction and the kafka
  JSON encoder spells a `datetime` otherwise than the trail, so the log steps in whole seconds
  and its `ts` is the same string in the table, the message and the trail.
- **On kafka** (`Model.kafka_recipe`) redpanda's modify-data produces the recipe's INSERTs --
  each entity's per-set rows times `--size`, the next period per size unit -- instead of
  re-emitting the seed, whose keys and counters would repeat; it needs create-data first.

## The revops model: the CRM and product side of finance, for files

`models/revops/` is what a file domain holds next to a `finance` database: `sf_accounts`, the
accounts in finance's `accounts.csv` with an owner and a rating (so every `Id` is a
`customers.salesforce_account_id`), `sf_opportunities`, zero to five per account, and
`product_usage_daily`, a row a day for every account whose current subscription is live, its seats
the subscription's quantity (`--size` thirty-day blocks up to finance's frozen now). Columns keep
Salesforce's API names, as an export of the org would. It exists for the medallion demo that joins
a MySQL CDC stream of finance with files in S3.

- **Built on finance's seed, not a copy of it.** finance exposes `load_accounts()` and
  `current_subscriptions()` (a customer's first subscription is drawn first from its own RNG, so it
  is the same at every size); revops reads both, so the two models cannot drift apart.
- **Accounts and opportunities are snapshots; usage appends.** An UPDATE changes an account's
  rating, owner, type or headcount, or moves an open opportunity a stage on (won from Negotiation,
  lost one time in five); an INSERT opens an opportunity, and one time in four adds a prospect
  that finance does not bill. A usage INSERT is the next day, every licensed account at once. The
  model replays (`Model.replays`), as bronze does: the next day and an opportunity's stage depend
  on the earlier runs. A usage row is a function of its account and day alone.
- **A change is stamped after everything the seed holds** -- some accounts were created after
  finance's frozen now -- one second after the last change, so an incremental read on
  `LastModifiedDate` sees each.
- **Files only**: no SQL dialect has DDL for it. Rejected: the `salesforce` model in an org --
  its load wipes the org and mints new Ids, so finance would not join, and it has no
  modify-data.

## redpanda: topics, partitions and the shape of a message

A redpanda domain is a topic prefix; its data plane produces one message per row to
`<prefix>.<entity>`, keyed by the row's first field so a row lands on the same partition run to
run -- JSON, unless the model says otherwise (below). Its own `create-model`, `create-data` and `modify-data` (`redpanda/domain/`, the rules in
`redpanda/shape.py`, pure so a dry run plans what a real run does):

- **`create-model` creates every entity's topic**, before anything is produced. A producer
  creating a topic gets the broker's default partitions, and a regex subscription -- how one
  stream publisher reads several topics -- sees only the topics that exist when it looks.
  `--up-to-partitions N` gives the i-th entity `i mod N + 1` partitions, so topics side by side
  differ; the counts are kept in the domain's meta (`PARTITIONS`), which a create-data reload
  makes the topics again from.
- **`--entity A,B`** on create-data and modify-data writes those topics alone, so a topic can
  exist and stay silent.
- **`--schema-changes [add,drop,retype|ALL]`** varies the messages row by row: row j as the
  model made it when `j mod (k+1) == 0`, else the next of the k kinds -- an extra `xp_extra`
  field, the last field left out, the first field another JSON type. The `--emit-ops` trail holds
  each row as sent, so a check reads what the consumer was given. The shared create-data takes the
  reshaping as a `prepare` function from the system's own module rather than a backend hook: a dry
  run must not reach the system, and a test pins that it does not.
- **A topic the broker will not delete is an error**, naming each one and why; the rest are
  still deleted, and one already gone counts as deleted. Destroy, a create-data reload and
  `drop_all_tables` all delete this way, so a failed destroy keeps the domain's descriptor and
  can be run again (`--force` warns and removes it anyway). The deletes were best-effort and
  silent: the domain went, its topics stayed, and a broker full of them refused new partitions
  ("Can not increase partition count due to memory limit"), which failed eight of the ten kafka
  lanes of a full xp run.
- **The `redpandasasl` type** is a broker every Kafka client authenticates to, as one user
  (`tdd`, SCRAM-SHA-256, a generated password in the descriptor and in every domain made from it):
  the user is created, made a superuser and SASL then enabled through the admin API, which SASL
  does not guard. Every client the backend makes -- the admin client, the data plane's producer,
  the readiness probe's `rpk` -- authenticates when the meta has a user; the data-plane handle
  carries the credentials, quoted, so nothing else is needed to reach them. It is the redpanda
  backend with SASL forced on (what `redpanda` gives with `--sasl on`), registered as a type of
  its own as `mysqlcdc` is to `mysql`: `create --type ALL` makes it and it owns a port slot. One
  SASL broker beside the plain one rather than a listener of each on one broker, which would
  mean a cluster config per listener for a setup a single suite needs. Its `domain/` re-exports
  redpanda's create-model, create-data and modify-data: the dispatcher finds a type's commands by
  its slug, not its base class, so without them it would get the shared ones (no partitions or
  schema changes, and an update/delete recipe a topic refuses).

## redpanda: Avro and Protobuf messages

A model names the entities whose messages are not JSON in its `model.json`
(`"message_formats": {"page_view": "avro", "order_placed": "protobuf"}`, the `shopevents`
model); `create-model` records them in the domain's meta (`MESSAGE_FORMATS`) and the data-plane
handle carries them, so every produce encodes by them (`redpanda/wire.py`).

- **Every schema is made from the entity's columns** (those a message carries, `auto` ones
  left out), so nothing is kept beside the model to drift from it. Avro is the schema the file
  domains write (`tdd.<Entity>`); a message is the record's binary encoding, no container
  header. Protobuf is one `.proto` per entity, `package tdd`, a message named after the entity
  in CamelCase, a field per column in column order, a nullable column `optional` so a null is
  absent rather than zero; a decimal, date or time travels as its text, Protobuf having none.
- **The descriptor is built, not compiled**: compiling the `.proto` text needs `protoc`, which
  no toolset pins. `proto_text` renders the same declaration for a consumer; a test compares
  the two field by field, and protoc compiling the text to the identical descriptor is in
  `.claude/VERIFIED.md`.
- **`domain create --registry on`** (meta `REGISTRY`, replayed by `manifest`) frames those
  messages in the Confluent wire format: `0x00`, the schema id big-endian, the message index
  `0x00` for Protobuf, then the payload; each schema registered under `<topic>-value` in the
  system's registry over its REST API, with the standard library. Registering a schema already
  there returns its id, so every produce registers and no id is stored; destroy and
  delete-model delete the prefix's subjects, best-effort. A domain-level choice rather than a
  per-run flag: a topic mixing plain and framed messages is one no consumer reads. JSON is never
  framed.
- **`domain create --message-format json|avro|protobuf`** (meta `MESSAGE_FORMAT`, default
  json, replayed by `manifest` as `message-format`) is the format of every entity the model does
  not name: a suite reads every bronze table as Avro in one domain, as Protobuf in another. A
  domain's choice for the reason `--registry` is. A table the format cannot name -- Avro and
  Protobuf names are identifiers, bronze's `@td.cdc.*` columns are not (`wire.unencodable`) --
  is left out of it and the run says so: its topic exists and gets nothing, its rows are not in
  the trail, and a recipe run leaves it out of the plan, so the state continues only what was
  produced. Rejected: JSON for that topic alone (a consumer of the domain's format would meet a
  message it cannot decode), renamed fields (the one topic whose fields are not the table's).
- **`create-model --schemas-dir DIR`** writes `<entity>.avsc` / `<entity>.proto` for a consumer,
  every entity in the format its messages take, and the report names the Protobuf message
  (`tdd.OrderPlaced`) and each table left out.
- **`--schema-changes` is refused on such a topic**: an Avro or Protobuf message is its schema's,
  and no row can add, drop or retype a field of it.

## adminaws, adminazure, admingcp, adminsnowflake, admindatabricks: a cloud account's administrator

Five credential-only systems (`CloudAdmin`, `nature/credential/cloud_admin.py`), one per cloud,
each holding who the admin is, in which account, and the secret that signs in as them:

| Type | Fields (secret in bold) |
|---|---|
| `adminaws` | `account_id`, `admin_user`, `access_key_name`, **`access_key`**, **`secret_key`**, `expires_on` |
| `adminazure` | `admin_user`, `app_registration_name`, `secret_name`, `tenant_id`, `client_id`, **`secret_value`**, `expires_on` |
| `admingcp` | `project_id`, `service_account_name`, `organization_id`, `admin_user`, **`secret_json`**, `expires_on` |
| `adminsnowflake` | `account` (`ORG-ACCOUNT`, to connect), `account_locator` (for reference), `admin_user` (the PAT's user), `pat_name`, **`pat`**, `role` (the PAT's restriction), `warehouse`, `expires_on` |
| `admindatabricks` | `host` (the workspace's URL), `admin_user` (the service principal's name), `client_id` (its application ID), **`client_secret`** (one of its OAuth secrets), `expires_on` |

- **Created like any credential system**, from `<TYPE>__<KEY>` (`ADMINAWS__ACCESS_KEY`, ...): `tdd env
  set --secrets --vault @admin` sweeps the vault holding their items, which are `tdd
  system 1p-template --type adminaws`'s, titled with the type's prefix. Another account of a
  cloud is another item (`ADMINAWS_PROD`) and another system, created with `--env-prefix
  ADMINAWS_PROD`. The account setup and the console steps that give each value are in the
  [admin tool's README](../tabsdata-dev-tool-admin/README.md).
- **No domains, no port slot.** There is nothing to carve out of an account's administrator, so
  `domain create` refuses them (`supports_domains = False`), and nothing of theirs listens, so
  they are in `systems.NO_SLOT` and take no slot -- they sit at the end of the registry, so no
  other type's slot moves.
- **`expires_on` is the secret's expiry, kept apart from 1Password's own `expires`** field, which
  every credential item carries and `secrets_1p` never reads back. It is the one optional field
  (`CredentialAccount.optional_creds`): an access key does not expire. `adminsnowflake` turns that
  round: a PAT always expires, so `expires_on` is required and `warehouse` is the optional one.
- **`admingcp` checks its key at create, offline**: JSON, a service account's, whose
  `client_email` is `ADMIN_USER`. A key pasted into the wrong item fails here, not at the first
  gcloud call. The others are checked for presence only, as every credential system is; `tdd
  admin <cloud> --status` is the check against the cloud.
- **`tdd admin aws|az|gcloud|snow|databricks` runs the cloud's CLI with the descriptor** (default: the system named
  after the type), read through `tdd system info`; a test here holds its defaults in step with
  these types.

## awsglue: an S3 destination with a Glue catalog

`awsglue` is where a subscriber uploads parquet files and registers them as tables, the target
of tabsdata 1.x's `S3Destination(catalog=AWSGlue(...))`. It is `S3Store` (the bucket, under
`SYS_PATH`) plus a Glue client on the same credentials and region. AWS-side setup:
the system tool's [README](../tabsdata-dev-tool-system/README.md).

- **A domain is a Glue database with the same name, located at its prefix.** The database is
  the domain's name lower-cased, with anything outside `[a-z0-9_]` turned into `_`: Glue
  lower-cases names, and Athena reads nothing else. It is recorded as `GLUE_DATABASE`, and its
  `LocationUri` is the domain's `URI`, recorded again as `TABLE_LOCATION`, so a table created
  without a location lands in the domain's prefix. An existing database is refused unless
  `--force`, which drops it first, as an occupied prefix is.
- **Destroy drops the tables first.** Glue's `DeleteDatabase` removes tables asynchronously,
  and a database recreated at once would find them still there, so `BatchDeleteTable` (100 per
  call) runs before it, then the prefix is cleared. A database already gone is no error.
- **The descriptors carry the 1.x catalog definition.** `CATALOG_DEFINITION` (JSON) holds the
  `pyiceberg.catalog.load_catalog(**d)` keywords 1.x's `AWSGlue` took: `type: glue`, Glue's
  `client.region`/`client.access-key-id`/`client.secret-access-key`, their `s3.*` twins, and
  `glue.id` when `CATALOG_ID` names another account's catalog. Blank keys are left out, so
  pyiceberg falls back to boto3's chain as tdd does. A domain forwards it unchanged, because the
  database is a table identifier's namespace (`<GLUE_DATABASE>.<table>`), not a catalog setting.
- **Purge never leaves the system's root.** A region's catalog is account-wide, so
  `list_domain_entities` names only the databases whose `LocationUri` is under the system's
  `LOCATION` (and the prefixes there). Even `--external-prefix ''` cannot drop another
  team's database.
- **No models.** It is a destination: the product fills it, so the model and data verbs are
  gated off. Rejected: staging the models' files as `s3` does and registering them, which would
  make the domain a source nobody asked for. Rejected: pyiceberg in `deps-systems`, since every
  lifecycle call is plain Glue through boto3, already pinned.

## redshiftprovisioned, redshiftserverless: Amazon Redshift

Two types over one base (`redshift/backend.py`, `Redshift`: `ManagedHosting` + `SqlDatabase`):
an endpoint tdd attaches to, administered as a superuser, an S3 staging area and one IAM access
key. AWS-side setup, with `tdd admin aws`: the system tool's
[README](../tabsdata-dev-tool-system/README.md).

| Key (system) | Both | provisioned | serverless |
|---|---|---|---|
| from `<TYPE>__<KEY>` | `HOST`, `PORT` (5439), `DATABASE` (`dev`), `ADMIN_USER`, **`ADMIN_PASSWORD`**, `REGION`, **`ACCESS_KEY`**, **`SECRET_KEY`**, `BUCKET`, `SYS_PATH`, `COPY_ROLE_ARN` (`default`) | `CLUSTER_ID` | `WORKGROUP` |
| derived at create | `DEPLOYMENT`, `STAGING_URI`, `STORAGE_OPTIONS`, `LOCATION`, `VERSION` | -- | `IAM_DB_USER` |

A domain descriptor is what a test needs and nothing else: `DEPLOYMENT`, `HOST`, `PORT`,
`DATABASE`, `SCHEMA` (`public`), the owner's `USER`/`PASSWORD`, `DB_USER` (who the access key
signs in as), `CLUSTER_ID` or `WORKGROUP`, `REGION`, the key, `BUCKET`, `STAGING_PATH`
(`<SYS_PATH>/<domain>`), `STAGING_URI`, `STORAGE_OPTIONS`, `COPY_ROLE_ARN`, `VERSION`, a
`SQLALCHEMY_URI`/`URI` pair, and the `SYS_*` admin trio destroy uses.

- **A domain is a database owned by a user of its name, who owns `public` too**, the schema a
  test creates and drops tables in. The admin is a superuser because on Redshift only one creates
  users (`CREATEUSER` *is* superuser); the cluster's or namespace's admin is that user.
- **How the key becomes a database user is the one difference.** Provisioned:
  `GetClusterCredentials` names the domain's own user (`AutoCreate` off), so `DB_USER` is
  `USER`. Serverless: `GetCredentials` names no user -- the key's IAM user is `IAM:<name>`, one
  for every domain -- so a system create asks the API who it is (`IAM_DB_USER`), and a domain
  grants it `ALL` on its database (CREATE, TEMP) and on `public`. The first sign-in is what
  creates that user, so the grants follow one. Destroy drops the database, and its grants with
  it; the IAM user is the system's and stays. Rejected: an IAM user per domain (the system would
  need `iam:*`, an admin's power, for every domain create).
- **A create ends by signing in with the key**, as a test does, and creating, filling, altering
  and dropping a table and a temporary one. A policy or a grant that does not work fails the
  create, naming the statement, instead of the first test. A system create checks the key too:
  `DescribeClusters` (and that the endpoint is `HOST`) or `GetCredentials`.
- **Names are lower case** (`lowercase_names`, which `domain create` honours): Redshift folds
  identifiers, and `GetClusterCredentials` takes a lower-case user and database only. At most
  63 characters: the API takes 64.
- **psycopg2 directly, not SQLAlchemy**: Redshift speaks the PostgreSQL 8.0 protocol, the
  postgresql dialect asks a new connection things Redshift does not answer, and nothing here needs
  more than a cursor. Every connection is `sslmode=require`. `DROP DATABASE ... FORCE` (no `IF
  EXISTS` there, so it is asked first) ends sessions a test left open.
- **Round trips are the cost, so a command makes few.** From a laptop in Buenos Aires a connection to
  eu-west-1 took 1.6 s (TLS and the sign-in) and a statement 0.3 s, against which Redshift's own work
  is small; a create was 16 s. A backend keeps every connection it opens until the command ends,
  so the listing `domain create` makes shares the maintenance database's connection with the
  create (and serves its existence check); the admin's connection into the new database and the
  key's credentials and sign-in run side by side, as do the listing's database and S3 halves; the
  key's checks go as one query in one transaction, rolled back; an owner is granted nothing it
  owns. A create is 8-9 s from there, most of it three connections and a process start.
- **One model, employees, and its data; no modify-data.** A domain is what the product writes
  into and, for a source's tests, what it reads. Model and data go over the owner's cursor, not
  the shared SQLAlchemy plane, for the reason above: the DDL is one query, and the load is
  multi-row INSERTs sent a megabyte to a round trip, all in one transaction (a reload of 2,500
  rows is 7 s from there). One DDL serves both types (`redshift/domain/models`,
  `ddl_from_slug`). It declares no keys: Redshift enforces none and its planner trusts the ones
  declared. On serverless a test reads as the access key's user, which owns no table the owner
  made, so installing the model grants it `SELECT` on them.
- Nothing listens here, but each type owns a port slot, as every type with domains does.

## The two backend bases

All eight postgres types hand a new domain's owner the `public` schema of its own database
(`ALTER SCHEMA public OWNER TO`, on a connection to that database). Creating a database owned by a
role is not enough to let it put a table there: since PostgreSQL 15 `public` belongs to
`pg_database_owner` -- implicitly the database's owner, which is why a stock server and Cloud SQL
appear to need nothing -- while Azure Flexible Server's template gives it to `azure_pg_admin` and
everyone else USAGE alone. Saying it outright makes the eight behave alike on any server.

**Two coordinates per system.** Every system names its *hosting* and its *nature* as its two
bases, and each axis owns its own half of the backend contract, never the same method:

- **Hosting** (`_common/hosting/`) -- where it runs, and who starts and stops it -- owns the
  system lifecycle: plan, provision, destroy, status, restart, stop, images, ports. `container/`:
  `SingleContainerHosting` (one `docker run`: host port and password, image pull for the host's
  architecture, `linux/arm64` or `linux/amd64`, readiness wait) and `ContainerStackHosting` (a
  docker-compose stack), both on `ContainerHosting`, which also gets a system's images onto the
  machine (`fetch_images`: pulled from their registry, or built here for an image nobody
  publishes -- `gcslocal`'s, tagged after its inputs so it is rebuilt only when they change). Beside them, what only local containers need: `images` (every
  container system's image, tag and platform), `hostname` (the hostname a create advertises)
  and `ports` (each system type's host-port slot). `attached/`: systems that exist on their
  own, which tdd attaches to but never runs -- `RemoteHosting` (a service it only calls),
  `ManagedHosting` (a provider-run instance) and `LocalHosting` (the host machine), all on
  `AttachedHosting`. `native/`: `NativeHosting`, a server tdd runs as a process on this
  machine from binaries it downloads (`download`) -- the container's lifecycle, port slot and
  `--sys-hostname`, with a directory per system where a container has its name (below). Three
  capability flags say what a hosting can do, so no verb asks "is it a container" for
  something a native server does too: `supports_restart` gates `restart` (and says whether
  `stop` has anything to stop), `fetches_binaries`
  `fetch-bin` (`fetch_bin`: a container's images, a native system's archives),
  `advertises_host` `--sys-hostname`; `is_container` is left gating `connect`, which tunnels
  to a container's descriptor.
- **Nature** (`_common/nature/`) -- what it is -- owns the domains, the data plane and the
  capability flags. `server/`: `Server` (a process at HOST:PORT, administered as the login its
  hosting records) and `Messaging` (a domain is a set of topics; the log only appends).
  `database/`, on `Server`: `SqlDatabase` (below), `SqlWarehouse` (a SQL database whose domain is
  a schema inside the account's namespace: snowflake, databricks, bigquery) and
  `DocumentDatabase` (a database with its owner; no data plane yet). `file/`:
  `FileStore` (staged data files under a root) and `ObjectStore` (under a bucket prefix), whose
  `object/` holds one store per protocol -- `S3Store`, `GcsStore`, `AzureStore` -- shared by
  the real cloud system and its local emulator.
  `credential/`: `AiProvider`, `Application`, `Registry` (container registries: docker) and
  `Synthetic` (data generated on ingestion) on `CredentialAccount`.

The hosting writes the endpoint into the system meta and the nature reads only that meta. A
nature paired with an attached hosting also supplies `complete_plan` (what it derives from the
resolved options) and `probe_system` (whether the system answers), which create and status
call. `hosting` and `nature` are also attributes of every system.

**`SqlDatabase`** (`_common/nature/database/sql.py`) for the SQL databases -- mysql, postgres,
oracle, db2, mssqlserver, clickhouse, starrocks and the managed postgres three; druid and
bigquery wear the nature but keep domain planes of their own. A system supplies only its dialect
hooks: the SQLAlchemy driver and identifier quote, the create/drop-domain SQL and the
schema-listing query, and the server's own schemas that must never be read as domains; its
hosting supplies the rest (on a container: image, server flags, readiness probe). TCP admin over
SQLAlchemy, per-domain provisioning, model and data loading and delta application live here once.
The postgres family is the one SQL dialect on two hostings, so its SQL lives in
`postgres/dialect.py` (`PostgresDialect`), which the container `Postgres` and `ManagedPostgres`
each pair with their hosting. A model is available
for a system exactly when `<slug>/domain/models/<model>/<slug>.ddl` exists, which is what lets the
generic `models`/`create-model`/`create-data`/`modify-data`/`delete-data`/`delete-model` serve
every dialect. Two session hooks: `session_setup()` runs first on every data-plane connection
(Oracle's NLS formats); `concurrent_session_setup()` only on the connections of a modify-data
`--trx-mode interleaved|nested` schedule (`trx`, `sql_runner.run_sql_schedule`) -- the dialect's
lock-wait timeout, and for MySQL READ COMMITTED -- see the domain design doc for why.

**Every engine checks the client its driver loads first** (`engines.create_engine`, the only
`create_engine` of the package, a test holds it). Every driver is a toolset package and needs
nothing more, cloud SDKs included (credentials come from the descriptor, never from a CLI login),
except `pyodbc`: it loads unixODBC and a registered Microsoft ODBC Driver 18, and on macOS that
driver loads OpenSSL only from `<brew>/opt/openssl/lib`, only 1.0, 1.1 or 3.x -- so the day
Homebrew points that link at OpenSSL 4, every connection fails with 3 still installed. None of it
is a binary `bin-reqs.txt` can list, so the check runs before the first connection and its error
carries the fix (`brew install unixodbc`, the msodbcsql18 install per platform, `ln -sfn
<brew>/opt/openssl@3 <brew>/opt/openssl`). Rejected: rewording the ODBC error after the fact --
it arrives as a connect failure in the middle of `domain create`, with no reliable text to match.

**What `modify-data` inserts into airportdb is defective on purpose** -- `airport.iata`
missing or lower case, `airport.name`, `passenger.firstname` or `.lastname` lower case, a
passport `C<7 digits>X` -- each defect at a share the run's seed sets (5-60%, its insert
block `i // FIXED_SEED_INSERT_STRIDE` stepped by the golden ratio, so a few seeds apart two
shares are never close). A data-quality check over the changes then sees every share move
from one run to the next (`xp`'s `dataquality/_trends`); the seed data stays clean, and a
seed repeats exactly. No defect is an empty string, which Oracle stores as NULL in a NOT
NULL column, and a bad passport keeps the column's unique key. Rejected: a regex in the
suite over the seed's digits in the inserted values -- it varied as well, but depended on
the seed stride and the order of the suite's calls, and said nothing to a reader.

**Its `weather` inserts are for categorizers**, which bin a numeric column: the four
tables that changed had no number but a surrogate key, and `weather` has five measures,
no foreign key and nothing referencing it. Each reading is spread around a centre at the
run's phase of that measure (the same golden-ratio step), so a histogram moves from one
run to the next; 2-10% are sensor faults, 1 or more past the measure's plausible range,
so a scale spanning that range sees its under- and overflow. The ranges -- station 1-8,
wind direction 0-360, wind 0-64, humidity 0-100, temperature -30-50 -- are what the
trends suite's scales span. An insert's key is a minute per ordinal from the day after
the seed's last; an update rewrites one of station 1's eight readings on that last day,
which every size has, as the inserted ones' keys cannot be found from an ordinal.

**A `postgrescdc` domain owns a replication slot**, named after its database (lowercased,
hashed past 63 characters) and recorded as `REPLICATION_SLOT`: the slot its stream publishers
use, with `replication_slot_behavior="reuse"`. Slot names are server-wide, so a slot a function
names for itself collides with every other run on the system. Destroy ends the slot's reader --
a stream publisher can outlive its project -- and drops it before the database, which Postgres
will not drop while any slot is on it, `WITH (FORCE)` or not. Every other slot on the database
goes too, a stream's own (`replication_slot_behavior="create"`) included: a logical slot
belongs to one database, and nothing can read it once that is gone. Rejected: leaving such a
slot to its creator -- no suite has a step to drop one, so every teardown left the database
and its slots behind.

**`postgresnative`** (`postgresnative/`, `NativeHosting` + `PostgresDialect`) is the `postgres`
container without docker: the same options (port, password, `--sys-hostname`), the same server
settings (`postgres.backend.SERVER_SETTINGS`, `-c` flags there, `tdd.conf` here), the same block
and the plain system's DDL. Each system owns `<tdd_dir>/data/system-native/<system>/` -- its own
`postgresql/` tree, `data/` (the cluster), the server's and pg_ctl's logs -- recorded as
`NATIVE_DIR`, so two systems share nothing but the download cache and destroy is a stop and a
removal. pg_ctl runs with its output in a file, never a pipe: the server it starts inherits what
pg_ctl was given, and a pipe a server holds open is a read that never returns. The server listens
on TCP alone (`unix_socket_directories = ''`: a socket in `/tmp` would live outside the system's
directory, one inside it can pass the socket-path limit), on loopback unless `--sys-hostname`
names another host, and every connection authenticates with SCRAM, the superuser's too.
initdb uses the `builtin` provider's `C.UTF-8` (PostgreSQL 17+): code-point order and Unicode
case mapping, the same on every machine, where a libc locale may be missing -- so text sorts as
`C` here and as `en_US.utf8` in the container.

The binaries (`postgresnative/binaries.py`) are theseus-rs's PostgreSQL build, fetched as
tabsdata-os's `cache_postgresql.py` does into the same cache, `~/.theseus/postgresql`, under the
same name and pin (`18.6.0`, `TD_POSTGRESQL_VERSION` overriding it): one download serves both.
The target triple comes from the platform rather than `rustc`. A fresh download is checked
against theseus's `.sha256`; a cached one is not, since that script rewrites the Linux archive in
place to bundle its libraries -- which tdd does not do: the server runs on the machine that
fetched it. pgvector (`PGVECTOR_VERSION`, `0.8.7`) is in a `postgresnativepgvector` system's
tree, and only there, installed the way
theseus's `postgresql_extensions` installs one (libraries to `lib/`, `.control`/`.sql` to
`share/extension/`, each file by its bare name). theseus builds none, and nobody publishes one
build for the three systems at PostgreSQL 18, so each takes the build that reaches furthest on
it: macOS Homebrew's bottle (by version tag from ghcr; the oldest macOS's, which every later one
runs; checked against the digest it is named by), Linux the PostgreSQL project's own apt package
for Ubuntu 22.04 (PGDG; libc only, at glibc 2.17 symbols -- read with the standard library, a
`.deb` being an `ar` around a tarball; taken from PGDG's archive, `apt-archive.postgresql.org`,
once its pool has replaced the pinned build with a newer one), Windows `andreiramani/pgvector_pgsql_windows`'s release
for the major. Rejected: Homebrew's Linux bottle, which needs glibc 2.38 (no Ubuntu 22.04, Debian
12 or RHEL 9); portal-corp's `pgvector_compiled`, the source theseus's crate knows, which stops
at PostgreSQL 16; building from source, which needs a compiler (MSVC on Windows) and runs
downloaded code.

**pgvector is a system type, the extension a domain's choice.** pgvector is installed on a
server, for every database in it; it is created in one database, which others on the same
server need not share. So the two `*pgvector` types are the plain ones with the files installed
-- `postgrespgvector` the container on `pgvector/pgvector` (`images.POSTGRESPGVECTOR`, 18.6 with
pgvector 0.8.7, the pair the native tree carries), `postgresnativepgvector` the native server
with them in its tree -- and installed is all they promise, as a DBA who only installed the
package would: creating the extension is the product's job and its tests'. A domain is
therefore created with pgvector off; `domain create --pgvector on` (`postgres/pgvector.py`,
`PgvectorDomains`) stands for the DBA who also created it, running `CREATE EXTENSION vector` in
its database as the superuser (pgvector is not a trusted extension) and recording `PGVECTOR`,
which `manifest` replays. The plain `postgres`, `postgrescdc` and `postgresnative` have no
`--pgvector`: the extension cannot be created where it is not installed. Rejected: pgvector in
every postgres -- a test of the product's own install path could then never see a server
without it.

**`llamacpp`** (`llamacpp/`, `NativeHosting` + `AiProvider`) is a local LLM: llama.cpp's
`llama-server` serving **one model** over the OpenAI-compatible API, so Tabby and the evals run
without a cloud key. A domain is the credential copy every `AiProvider` makes; several models are
several systems. The server answers to the model's own name (`gpt-oss-20b` for
`ggml-org/gpt-oss-20b-GGUF`, the tag kept), exported as `MODEL`; it serves its one model
whatever name a request gives, so the name only labels it. It carries a generated key (`--api-key-file`, never argv): with
`--sys-hostname` it listens on every address. `--ctx` is per request slot: `--parallel P
--kv-unified --kv-unified-per-slot CTX` sizes one pool of P x CTX and caps each slot, so `CTX` is
exactly the context window a client may assume. The build is one llama.cpp release
(`binaries.PINNED_BUILD`; releases are prereleases cut several a day, so the pin moves on
purpose), the platform's archive checked against the digest GitHub's release API records and
cached in `<tdd_dir>/data/system-native-cache/llamacpp/`. The model is not tdd's to keep: the
server pulls it (`--hf-repo`) into the Hugging Face cache it shares with `huggingface_hub`
(llama.cpp's order: `LLAMA_CACHE`, else `HF_HUB_CACHE`, else `HUGGINGFACE_HUB_CACHE`, else
`HF_HOME/hub`, else `XDG_CACHE_HOME/huggingface/hub`, else `.cache/huggingface/hub` in the home
folder; those pass through while every `LLAMA_ARG_*` is stripped), so a model a developer already pulled is
reused and one tdd pulled is kept when the system goes. That download is why the type is in `NOT_IN_ALL`, out of `--type ALL`. And before every start --
create and restart alike, before anything is downloaded -- the model must fit (`llamacpp/fit.py`):
the files `-hf` would take (llama.cpp's own `find_best_model` rule: the tag, else `Q4_K_M`, else
`Q8_0`, else the first model file, never an `imatrix` or a sidecar, every shard of a split), sized
by Hugging Face's API, + 2 GB of compute buffers + the context of every slot (`--parallel` x `--ctx`
tokens, the pool llama.cpp allocates) at a fifth of the weights per 128k tokens (gpt-oss-20b with
two 64k slots: 12.1 GB of weights, 3.4 GB beside them; a model without sliding window attention
takes more), within three quarters of the machine's memory (what macOS gives its GPU by default),
and what is not cached yet + 5 GB on the cache's disk. Refused, it names the numbers; memory in
use right now is only a warning, since it comes and goes. `--fit-check off` skips both. Create
records the weights' size in the descriptor (`WEIGHTS_BYTES`), so a restart checks the memory
without the network, and it checks before stopping the server, so a refusal leaves it running.
There is no pg_ctl: the server is started detached (its own session on POSIX, a detached process
group on Windows) with its output in a file, its pid and start time recorded, so a later
process given the same pid is never taken for it; psutil stops it and its children on every
platform, killing what outlives the timeout. The recorded start time is matched to within a
second: Linux derives it from a boot time that clock adjustments can move. Either archive may
hold one top-level directory, which is dropped; the Windows zip is flat so far. Ready is `GET /health` 200 (no key; 503 while the
model loads), polled for up to an hour, since the first start downloads gigabytes.
Rejected: llama-server's router mode (a domain per model, loaded on demand), which needs a
preset file the router rereads and whose load and unload behaviour is unverified -- the next
step if one server should serve several models; Ollama, whose archives are 0.2-1.6 GB against
llama.cpp's 16-25 MB and whose default context is 4096 tokens; docker, which has no GPU on macOS.

**`ManagedPostgres`** (`postgres/managed.py`, `ManagedHosting` + `PostgresDialect`) for provider-managed PostgreSQL -- AWS RDS
(`awspostgres`), GCP Cloud SQL (`gcppostgres`), Azure Flexible Server (`azpostgres`). They differ
in almost nothing the toolkit cares about: nothing runs locally, so `create` reads the connection
from the `<SYSTEM>__` environment and probes it, and the master user is **not** a superuser, which
is what shapes the DDL. A domain is a DATABASE owned by a dedicated role, and a non-superuser
master may only create a database owned by a role it belongs to -- so the owner role is created and
granted to the master *before* the database, and gets `CREATEROLE` so a test can add roles of its
own. Dropping a domain therefore drops the roles the owner administers between the database and the
owner: it is their recorded grantor and (PostgreSQL 16+) cannot be dropped while they exist -- but
only those **named after the domain**, never every role it administers, because of the next
paragraph.

A managed domain is also handed `td_across_projects` WITH ADMIN OPTION, creating it once per server
if it is absent. tabsdata's schemas grant their `across_projects` row-level-security policies TO
that one cluster-global role, and its dbmanager connects as the *domain's* user rather than as an
administrator: only a holder of ADMIN may grant a cluster-global role onward, so without this
`db upgrade` stops with "a database administrator has to run ...", and on a managed instance that
administrator is us. The role is shared with every other domain on the server, which is why destroy
matches the roles to drop by the domain's own name (`starts_with`) instead of by ADMIN membership --
dropping the marker would take every other domain's row-level security with it.

Two consequences worth keeping in view. Owner roles the master belongs to are listed as domain
entities, so a purge that died half way leaves a visible remnant that the next purge cleans rather
than an invisible one a create collides with. And that same listing is why a subclass must declare
its provider's `role_prefixes` (`rds_*`, `cloudsql*`, `azure_*`): those memberships are the
service's, not domains, and **purge drops what it lists**.

TLS is the per-provider part, and all three default to **`verify-ca`**: verify the chain, skip the
name. None of these leaves is reliably issued for the address the instance is reached at -- a Cloud
SQL leaf carries no IP SAN at all -- so `verify-full` is available but never assumed.

Where the root comes from is what actually differs, and it decides what the descriptor keeps. Cloud
SQL signs each instance with a CA of its own, published nowhere: the **certificate itself** is
stored (`SERVER_CA_CERT_PEM`), never a path, because a path into one machine's home directory is
not something a domain descriptor can inherit. RDS and Azure publish theirs, so what is stored is
the **URL** (`ca_url_key` -- `AWS_SERVER_CA_CERT_PEM_URL`, `AZ_SERVER_CA_CERT_PEM_URL`) and the root
is fetched from it, once per run: a copy taken at create is the one thing that goes stale without
anyone touching it, since both providers rotate on their own clock. A PEM handed in directly still
wins over the download, and a URL blanked on purpose is answered with the refusal rather than the
built-in one behind the reader's back.

Either way libpq wants a path, so the certificate is written into a temporary directory for exactly
as long as the connection needs it -- the admin connections and the loader's alike, so a domain's
model, data and change sets go over the same TLS its system was created with. That path never
reaches a recorded URI: it belongs to one machine and one run.
