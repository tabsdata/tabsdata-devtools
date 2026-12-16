<!--
# Copyright 2026 Tabsdata Inc.
-->

# tdd system & domain Guide

As of 2026-10-14

## What they are

`tdd system` registers a data platform under a name. `tdd domain` carves an isolated slice out of a system and fills it
with a model and data. Every xp suite and every manual test against a database, object store, warehouse or Kafka broker
starts from these two.

- **System**: one platform with its connection details. 17 types run locally as docker containers (mysql, postgres,
  mssqlserver, oracle, db2, starrocks, clickhouse, the three `*cdc` variants, mongodb, redpanda, redpandasasl, druid,
  and the local twins of the object stores: s3local, served by RustFS, azurebloblocal, served by Azurite, and
  gcslocal, served by cloudburrow, built here from a pinned commit plus our patch).
  23 are remote: managed Postgres (aws, gcp, az), warehouses (snowflake, databricks, bigquery, and Amazon Redshift as
  redshiftprovisioned and redshiftserverless, where a domain is a database, its owner and an S3 staging prefix; AWS
  setup in the system tool's [README](../packages/tabsdata-dev-tool-system/README.md)), object stores (s3, gcs,
  azureblob, plus a local `fs`), a lakehouse catalog (awsglue: an S3 bucket and its region's Glue catalog, where a
  domain is a Glue database; AWS setup in the system tool's [README](../packages/tabsdata-dev-tool-system/README.md)),
  credential-only services (anthropic, openai, typesafe, salesforce, dev, and docker, the Docker account Docker
  Scout signs in with) and the cloud admin accounts (adminaws,
  adminazure, admingcp, adminsnowflake, admindatabricks: an account's administrator credentials, created from `tdd
  env set --secrets --vault @admin` and run with by `tdd admin aws|az|gcloud|snow|databricks`; they hold no domains and take no port slot; setup in
  the [admin tool's README](../packages/tabsdata-dev-tool-admin/README.md)).
  3 run natively, from binaries tdd downloads: postgresnative, postgresnativepgvector and llamacpp, a local LLM
  (see [Local LLM](#local-llm)).
- **Domain**: an isolated container inside one system: a database, schema, folder, prefix, topic or dataset, whichever
  that system calls it. A domain has its own owner and credentials, one model and its data. Its name inside the system
  is `d_<user>_<build>_<domain>` unless you pass `--name-in-system`.
- **Store**: one encrypted descriptor file per name in `<tdd_dir>/data/system/` and `<tdd_dir>/data/domain/` (default
  `~/.tdd/data/`). Descriptors are AES-256-GCM under `$_TDD_CRYPTO_KEY`; every command that reads or writes the store
  needs that key. Reinstalling tdd never touches this directory. `--data-dir DIR`, on every verb of both tools, points
  one command at another store (`DIR/system/`, `DIR/domain/`), and `$TDD_DATA_DIR` does it for every command that gets
  no flag (how a test harness uses a scratch store).
- **Domain prefix**: `--domain-prefix P`, on every `tdd domain` verb, keeps a set of domains apart by name. A created
  domain is `P_<name>` (`tdd domain create --sys foo --domain bar --domain-prefix argh` makes `argh_bar`), a named one is
  looked up as `P_<name>` (a comma list, a destroy `"X*"` and a manifest's entries too), and `--domain ALL`, `list` and
  `manifest` take only the `P_` domains. A name already starting with `P_` is not prefixed again.

## Setup (once)

Setup takes a running docker, a signed-in 1Password CLI (`op`) and four commands.

1. Install tdd: `cargo make install` from the tabsdata-dt checkout, then source the loader so the
   `tdd` function exists.
2. Load the store key, and the cloud secrets if you are about to create cloud systems: `tdd env set --crypto --secrets`.
   `--crypto` fetches `_TDD_CRYPTO_KEY` from 1Password item `DevSecrets` and is needed in every shell. `--secrets` is
   needed only to create cloud systems: it exports their coordinates and credentials, every `<ITEM>__<FIELD>` in
   1Password vault `dev_xp` (for example `S3__BUCKET`, `SNOWFLAKE__PAT`). Once a system exists they live in its
   descriptor, so daily use needs `--crypto` alone.
3. Create the systems you need: `tdd system create --type postgres` makes one named `postgres`.
   `--type mysql,postgres,fs` makes several; `--type ALL` makes every type but llamacpp (made only by name) and
   the admin ones (`adminaws`, `adminazure`, `admingcp`, `adminsnowflake`, `admindatabricks`: a cloud account's root
   credentials); the
   remote ones fail unless their secrets are loaded. `--type ALL --admin` makes the admin ones and nothing
   else; `destroy --sys ALL` leaves them alone the same way. `tdd system fetch-bin --type T` pre-pulls images.
4. Check: `tdd system list`, then `tdd system status --sys ALL`.

Container systems get fixed host ports (a 100-port slot per type from 20000; see `docs/ports.md`). Remote systems read
their `<TYPE>__<KEY>` variables once, at create, store them in the descriptor and probe the connection.
`tdd system 1p-template --type T` prints the 1Password item a remote type needs.

## Daily use

Every new shell starts with `tdd env set --crypto`; without it no `tdd system` or `tdd domain` command can read the
store, and each one fails. After that, a domain's life is create, model, data, change, destroy. Systems stay up between
sessions.

```
tdd env set --crypto                                    # every new shell: loads the store key
tdd domain create       --sys postgres --domain pg1
tdd domain models       --domain pg1                    # models this system takes
tdd domain create-model --domain pg1 --model employees
tdd domain create-data  --domain pg1 --size 2           # 2 x 100 rows per sizeable table
tdd domain modify-data  --domain pg1 --sets 5           # Mix of inserts, updates, deletes
eval "$(tdd domain info --domain pg1 --format export)"  # connection values into the shell
tdd domain destroy      --domain pg1
```

- **Size**: `--size N` (default 1) gives every sizeable table N x 100 rows; reference tables stay fixed. For an empty
  domain, stop after `create-model`.
- **Changes**: `modify-data` takes `--ops Insert|Update|Delete|Mix`, `--entity`, `--sets N`, `--seed N|AUTO` and, on SQL
  systems, `--trx-mode serial|interleaved|nested|mix`. It is deterministic for a given seed, so a check can predict the
  result. `--emit-ops FILE` records every row it wrote.
- **Many at once**: `tdd domain create --manifest m.json` runs create, create-model and create-data for every entry
  (`{name, sys, model, size}`). This is how xp builds a suite's domains.
- **Housekeeping**: `tdd domain list`, `tdd domain status --domain ALL`, `tdd system restart --sys ALL` after a docker
  or laptop restart, `tdd system stop --sys ALL` to stop every container and native server and keep them for `restart` (a
  no-op for cloud and credential systems), `tdd system clean-docker --yes` to sweep stray `tdd_*` containers and volumes (a system's container is `tdd_<user>_<build>_<system>`, from
  `$TD_BUILD_USER`, else the login, and `$TD_BUILD_NUMBER`, else `0`). `tdd system destroy --sys X`
  refuses while the system has domains; `--force` destroys them first (a local container's
  domains simply go with it, their descriptors removed). On `destroy` a quoted `"PREFIX*"` selects every
  stored system or domain with that prefix: `tdd domain destroy --domain "sm_aks*"` clears a smoke run's domains.
- **On failure**: every command prints one line and writes the full log to `<temp>/tdd-<tool>-<verb>-*.log`.

## Getting connection details

To connect to a domain (host, port, user, password, database), use `tdd domain info --domain NAME`. Usually it is the
domain you want, since it carries its own credentials; `tdd system info --sys NAME` does the same for a system.
`tdd system check --sys NAME` only tells whether the store holds that system (`exists` in `--format json`, exit 0 either
way), without decrypting anything, so it runs before the crypto key is set; a script uses it to create a system only
when it is missing.
`--format` sets the output:

| `--format` | What it prints                                                 | Typical use                                              |
|------------|----------------------------------------------------------------|----------------------------------------------------------|
| `json`     | The descriptor as JSON                                         | Reading it, scripts and agents                           |
| `export`   | One `export KEY='value'` line per connection key, shell-quoted | `eval "$(tdd domain info --domain pg1 --format export)"` |
| `unset`    | One `unset KEY` line per key                                   | Clearing what `export` set                               |

`--prefix P` names the keys `P__KEY` (`PG1__HOST`). `--key K` (repeatable) prints only that key, and fails if the
descriptor has none; with `json` the result is an object of just those keys (`values` in the `ok` event), not the
whole descriptor. `--domain ALL` or a comma list prints several, each prefixed with
its own name.

## Models and data

14 models ship with tdd; 5 of them have tables that `modify-data` can change. Data is generated deterministically (seed
42), except sakila and world, which load the MySQL sample data sets, and salesforce, which loads a fixed snowfakery
recipe. Every model also carries an empty `xp_sentinel` table that suites write marker rows to.

| Model            | What it holds                                                                                                         | What modify-data changes                                                                                      |
|------------------|-----------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| airportdb        | Airports, airlines, planes, passengers, flights, bookings, weather                                                    | airport, passenger, weather (insert, update); booking (delete). Inserts carry deliberate data-quality defects |
| employees        | HR: departments, employees, titles, salaries                                                                          | employees (insert, update, delete); departments (update)                                                      |
| employeescdc     | CDC row-identity cases: a changing primary key, a composite key, a unique index without a key, no key, an audit table | all 5 tables (insert, update, delete)                                                                         |
| finance          | Subscription billing keyed to a snapshot of Salesforce accounts                                                       | customers, payment methods (insert, update); current subscriptions (update); events (insert, delete)          |
| revops           | finance's Salesforce accounts, their opportunities and daily product usage, for file domains                          | accounts, opportunities (insert, update: a new snapshot file); usage (insert: the next day)                   |
| bronze           | Bronze-layer arrival patterns: snapshot, upsert with and without soft delete, CDC stream, append-only events          | nothing                                                                                                       |
| courierlogistics | Hubs, couriers, customers, shipments, tracking events                                                                 | nothing                                                                                                       |
| hospital         | Wards, staff, patients, admissions, appointments, diagnoses, prescriptions                                            | nothing                                                                                                       |
| restaurant       | Menu, recipes, orders, purchase orders                                                                                | nothing                                                                                                       |
| sakila           | The MySQL sakila sample; size scales rentals                                                                          | nothing                                                                                                       |
| schoolgrades     | Years, teachers, classes, students, enrollments, grades                                                               | nothing                                                                                                       |
| supermarket      | Suppliers, products, warehouses, stock, stock movements                                                               | nothing                                                                                                       |
| world            | The MySQL world sample; size scales cities                                                                            | nothing                                                                                                       |
| salesforce       | Accounts and opportunities in a Salesforce org; size 1 only                                                           | nothing                                                                                                       |

`tdd domain models --domain D` prints the same for a domain's system: `*` marks a table that grows with `--size`, and
I/U/D the changes it takes.

## Which system takes which model

**M** = supported, and modify-data changes it · **S** = supported (create-model + create-data) · **C** = create-model
only · **-** = not supported. Systems with identical support share a column.

| Model            | mysql<br>mysqlcdc<br>postgres<br>postgrescdc<br>db2<br>db2cdc<br>awspostgres<br>gcppostgres<br>azpostgres | mssqlserver<br>oracle<br>snowflake¹<br>databricks¹ | clickhouse⁶ | starrocks | bigquery<br>redshiftprovisioned<br>redshiftserverless | fs<br>s3<br>gcs<br>azureblob² | redpanda<br>redpandasasl³ | druid⁴ | salesforce⁵ |
|------------------|:---------------------------------------------------------------------------------------------------------:|:--------------------------------------------------:|:-----------:|:---------:|:-----------------------------------------------------:|:-----------------------------:|:-------------------------:|:------:|:-----------:|
| airportdb        |                                                     M                                                     |                         M                          |      -      |     -     |                           -                           |               M               |             M             |   C    |      -      |
| employees        |                                                     M                                                     |                         M                          |      S      |     M     |                           S                           |               M               |             M             |   C    |      -      |
| employeescdc     |                                                     M                                                     |                         -                          |      -      |     -     |                           -                           |               M               |             M             |   C    |      -      |
| finance          |                                                     M                                                     |                         M                          |      -      |     -     |                           -                           |               M               |             M             |   C    |      -      |
| revops           |                                                     -                                                     |                         -                          |      -      |     -     |                           -                           |               M               |             M             |   C    |      -      |
| bronze           |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| courierlogistics |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| hospital         |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| restaurant       |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| sakila           |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| schoolgrades     |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| supermarket      |                                                     S                                                     |                         S                          |      -      |     -     |                           -                           |               S               |             M             |   C    |      -      |
| world            |                                                     S                                                     |                         S                          |      S      |     S     |                           -                           |               S               |             M             |   C    |      -      |
| salesforce       |                                                     -                                                     |                         -                          |      -      |     -     |                           -                           |               -               |             -             |   -    |      S      |

¹ modify-data in serial transactions only. ² modify-data appends only: pass `--ops Insert`. ³ Kafka has its own
commands: modify-data appends a fresh batch of the model's rows (no `--ops`; bronze's next inserts instead),
create takes `--registry` and `--message-format`, create-model `--up-to-partitions`, create-data `--entity` and
`--schema-changes`. ⁴ a datasource fills on ingestion, so there is no create-data. ⁵ size 1
only. ⁶ no modify-data; its dates end in 2299, so the `9999-01-01` of an open-ended employees row is stored as
`2299-12-31`. Not listed: mongodb, awsglue, anthropic, openai, typesafe, dev, docker, llamacpp and the four admin types take no
models.

SQL systems take a model when they have DDL for it, which is why bigquery and the two redshift types stop at
employees, clickhouse and starrocks at employees and world, and mssqlserver, oracle, snowflake and databricks skip
employeescdc, and why no SQL system takes revops, a model made for files. Object stores and Kafka take any generated
model but only append.

## Local LLM

`llamacpp` runs llama.cpp's `llama-server` on this machine, serving one model over the OpenAI-compatible API, so
Tabby and the evals can run without a cloud key. The server downloads the model on its first start (into the Hugging
Face cache, `.cache/huggingface/hub` in the home folder unless `LLAMA_CACHE`, `HF_HUB_CACHE`, `HF_HOME` or
`XDG_CACHE_HOME` say otherwise, kept when the system is destroyed), so create waits until it is loaded. Create and
restart first check that the model fits: its weights, 2 GB, and the context of every slot (it grows with `--ctx`
and `--parallel`) within three quarters of the machine's memory, and its download (when not cached) + 5 GB on the
cache's disk; a model that does not is refused before anything is downloaded (`--fit-check off` skips it).
Restart reuses the size create found, so it needs no network, and a refusal leaves the server running.

```
tdd system create --type llamacpp                                        # gpt-oss-20b, ~12 GB
tdd system create --type llamacpp --sys llama120 --llm ggml-org/gpt-oss-120b-GGUF
eval "$(tdd system info --sys llamacpp --format export --prefix LOCAL_LLM)"
curl -H "Authorization: Bearer $LOCAL_LLM__API_KEY" "$LOCAL_LLM__API_BASE/models"
```

The model answers to its own name (`MODEL`, e.g. `gpt-oss-20b`). `--ctx` is the context of each request (default 65536) and
`--parallel` how many requests run at once (default 2); `--accel vulkan` takes the Vulkan build on Linux and Windows
(macOS arm64 always uses Metal). The Linux builds are llama.cpp's Ubuntu ones, which a distribution with an older C
library may not run. `info` gives `API_BASE`, `API_KEY`, `MODEL` and `CTX`, what a client needs. Two
systems loaded at once share the machine's memory: `stop` the one not in use (it keeps its model for `restart`), or
`restart` only the one in use after a reboot.

## Gotchas

- **Type names change.** The SASL broker is now its own type, `redpandasasl`. A store still holding an old
  `redpanda_sasl` system fails the `kafka_sasl` suite with `no system named 'redpandasasl'`. Fix it with
  `tdd system create --type redpandasasl`.
- **Insert-only systems.** Object stores only append, so the default `--ops Mix` fails there; pass `--ops Insert`.
  A snapshot table (bronze's `brz_full_snapshot`, revops' `sf_accounts` and `sf_opportunities`) is the exception:
  it takes Mix and gets a new file of its whole state. Kafka (`redpanda`, `redpandasasl`) has its own modify-data, which appends a fresh batch for any model but
  bronze, whose next inserts continue its seed.
- **No key, no store.** In a shell without `tdd env set --crypto`, every `tdd system` / `tdd domain` command but
  `types`, `1p-template`, `clean-docker`, `fetch-bin`, `config` and help fails at once with ``run `tdd env set --crypto`
  first``; an old `TD_BACKENDS_CRYPTO_KEY` is named as no longer read.
