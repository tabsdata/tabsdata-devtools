<!--
Copyright 2026 Tabsdata Inc.
-->

# system

`tdd system`: external systems for testing -- databases in docker, object stores, warehouses,
kafka, credential-only services -- created, inspected and destroyed from one place, with their
connection details kept as encrypted descriptors.

## Shape

- Toolset `systems` (Python 3.12: several drivers ship no wheels for the newest CPython);
  depends on `deps-systems`, `common-core`, `common-systems`. Entry point calls
  `common.systems.main.run("system")`.
- `bin-reqs`: `docker`; `op` optional, checked where 1Password is read -- Windows has none. State: `<data_dir>/system` (`--data-dir`, every verb, else
  `$TDD_DATA_DIR`, else `<tdd_dir>/data`; see the common-systems design).

## How it works

- Verbs: `create/destroy/status/purge/restart/stop/fetch-bin/connect`, `types/1p-template/list/info/
  manifest/upgrade`. Talking to 1Password is not a system verb: `secrets` and `crypto-key` moved
  to `tdd _1p fetch`, which `tdd env set --crypto/--secrets` applies, and `1p-set` to `tdd _1p
  push` (2026-09-28) -- none touches a store or a backend, and each put an `op` call in the
  `systems` env. What stays is what needs a backend: `1p-template` and `info --format 1p`, which
  write a system's item.
  `clean-docker [--yes|-y]` stops and deletes every `tdd_*` container and volume -- the
  prefix all docker-backed systems use (`tdd_<user>_<build>_<system>`, the build identity of
  `$TD_BUILD_USER`/`$TD_BUILD_NUMBER`), and the name a system's data volume takes from its
  container -- descriptor or not; it lists them and asks first unless `--yes`.
- **The eight postgres types are one shape** (`systems/postgres/dialect.py`, which the
  container `Postgres`, the native `PostgresNative` and `ManagedPostgres` each pair with their
  hosting): `postgres`, `postgrescdc` and `postgrespgvector` are containers, `postgresnative`
  and `postgresnativepgvector` servers run from downloaded binaries in a directory of their own
  (the two `*pgvector` types are the plain ones with pgvector installed, created in no
  database), `awspostgres`, `gcppostgres` and `azpostgres`
  managed instances, and every one of them records the same block -- `INTERNAL_HOST`/`EXTERNAL_HOST`,
  `PORT`, `DATABASE`, `USER`, `PASSWORD`, `VERSION`
  (probed at create) and a `SQLALCHEMY_URI`/`URI` pair per plane -- plus only its own group
  (`DOCKER_CONTAINER_NAME`/`_ID`, `NATIVE_DIR`/`PGVECTOR_VERSION`, or `AWS_*` / `GCP_*` /
  `AZ_*`, and the TLS pair on the managed three). Which plane a reader wants is the reader's property, not the instance's, so
  neither is unqualified; a container has one address and records it under both names.
  Everything tdd does itself -- probe, status, DDL, loading a model -- goes over the external
  plane, since that is where tdd is. A domain carries the block with its own database and owner
  in it. All eight hold models and data; the managed three borrow the plain system's DDL
  (`ddl_from_slug`) and get the root certificate written to a temporary file for the length of
  a load (`data_plane_uri`, a context manager for exactly that reason).
- **1Password is a shape, not an integration** (`common.systems.onepassword`). `tdd _1p fetch
  --secrets 1p:VAULT` reads a vault into `<ITEM_TITLE>__<FIELD_ID>` variables, which are the
  `$<PREFIX>__<KEY>` a type's env-sourced options read; `--format 1p` writes that mapping the
  other way. `1p-template --type T` produces the item for a type before any system exists, and
  `info --sys S --format 1p` the same item carrying what the system actually has. `1p-template`
  speaks the item and nothing else, so it takes no `--format` at all. The title *is* the prefix (`--prefix` overrides it), a
  field id is its meta key lower-cased, a secret option is `CONCEALED`, and a
  host/port/user/password type is 1Password's `DATABASE` item rather than an `API_CREDENTIAL`
  -- no type has that shape today (the postgres family names two hosts, and `external_host` is
  not 1Password's `hostname`), so every item is a credential; the branch stays for a type that
  does. A backend's `onepassword_skip` keeps an option out of the item (`gcppostgres` and
  `azpostgres` carry their server CA as the certificate, never the local path to a copy;
  `awspostgres` carries neither, since RDS's is a download); a computed default is written in
  rather than left as `?`, which would be read back as the literal string.
- `tdd _1p push --vault 1p:V --entry PATH|-` files such an item, closing the loop: `1p-template`
  writes it, `_1p push` puts it in the vault, `_1p fetch --secrets` reads it back as the variables
  `create` needs. How it files (delete, then create; the item on stdin) is in the `_1p` design doc.
- Every descriptor read or write needs `_TDD_CRYPTO_KEY`; `create --force` replaces a descriptor
  an older key left unreadable. **No key fails fast**, on both tools: every verb but the four that
  never touch the store (`types`, `1p-template`, `clean-docker`, `fetch-bin`), `config` and help
  is refused before it starts with ``run `tdd env set --crypto` first: _TDD_CRYPTO_KEY is not set``
  (or `is shorter than 12 characters`). It used to fail at the first descriptor read: a create
  could provision before writing one, and a batch started a child per target, each failing the
  same way.
- **A verb exists when some type exposes it**, gated on a capability: `purge` on
  `supports_purge`, `restart` on `supports_restart` (a container or a native server; a stopped
  native one is started), `connect` on `is_container`. `fetch-bin` is ungated on purpose, so
  `--type ALL` is the handy way to get every image and archive at once (`fetches_binaries`:
  docker images, a native system's downloads into their cache) and a type with none is warned
  and skipped rather than failing the run; docker is asked for only when a container is in the
  selection. A verb aimed at a system that does not have it is rejected
  naming what that system does support.
- **`stop` is ungated too, and a no-op where tdd runs nothing.** It stops what `restart` brings
  back -- `docker stop` for a container, `docker compose stop` for a stack, `pg_ctl stop` for a
  native server -- and removes nothing: the container, its volume and the cluster stay. A
  system already down answers `already stopped`. A cloud instance, a service or a credential
  (`supports_restart` false) gets an ok saying there is nothing to stop, so `stop --sys ALL`
  quietens a machine whatever else the store holds; a tunnelled system is the far host's, as
  for `restart`. Rejected: gating it on `supports_restart` like `restart` (a batch over a mixed
  store would fail on every cloud system), stopping a managed cloud instance (billing and
  minutes-long state changes behind a verb people run to free a laptop).
- **`purge` takes `--external-prefix` and has no default**: the containers in a system come from
  more than one naming scheme (`tdd domain`'s `d_<user>_<build>_`, xp's `<XP_SHORT_ID>_`), so
  no prefix is safe to assume; `''` is every container. **A verbatim `domain create
  --name-in-system` already in the system fails** before anything is written: its caller named
  it (xp, one per run), so nothing picks a free one, and two runs drawing one name must not mix.
- Batch verbs run children through `tdd-exe` in parallel (`TDD_PARALLELISM`), heaviest first,
  and re-emit their events. The selector is `--type` for `create` (one system per type, named
  after it) and `--sys` for everything else, each a name, a comma list or `ALL`; on `destroy`
  (both tools) a name may also be `PREFIX*`, every stored target with that prefix, so a run's
  leftovers (`sm_aks*`) go in one command. A prefix matching nothing destroys nothing and
  succeeds, as a teardown should. Only destroy, and only a trailing `*`: every other verb has
  `ALL` or a list, and a `*` elsewhere is refused rather than read as a name no target has.
  Rejected: full globs (`fnmatch`) -- a prefix is what names here encode, and `?`/`[` in a
  selector would be one more thing to quote; `--sys-prefix P`
  prepends `P_`, `--manifest FILE` replays a YAML manifest (`--sync` reconciles the store to it),
  `--fail-fast` stops at the first failure, `--report FILE` writes a JSON run record and
  `--brief` prints one line per target (a failure keeps its output). Before
  any child starts, the parent parses each child's argv with the parser that child builds (per
  type, bound to its descriptor): an option no target takes is one error, not a failure per
  child after the batch has begun. A target the store lacks, a verb its type lacks, or a type in
  another toolset is left to its child, as before -- except in a manifest `destroy`, a
  teardown run whether or not its setup created everything, where an entry the store lacks is
  already destroyed: a warning, left out of the batch, not a failure. Parallel
  creates cannot compete for ports: every type owns a fixed slot, and `--ports` pins them.
- **`destroy --force` over a container system does not tear its domains down**: they live in
  the container being removed, so only their descriptors go (`domains_die_with_system`).
  Tearing down first was minutes per db2cdc domain, spent on a database about to be deleted.
  A tunnelled system and one that outlives the command still get the per-domain teardown.
- **`ALL` is every type that may be made without naming it** (`systems.slugs_for_all()`), for
  `create` and `fetch-bin` alike: a type in the registry's `NOT_IN_ALL` is left out, because
  creating it costs what nobody should pay by accident -- `llamacpp` downloads a model of several
  gigabytes.
  Named alone or in a comma list, it is created as any other.
- **Admin systems are out of reach of the broad selectors.** `is_admin` (a class flag every
  type has; true on the `cloud_admin` nature: `adminaws`, `adminazure`, `admingcp`,
  `adminsnowflake`, `admindatabricks`, a cloud account's root credentials) keeps them out of `create --type ALL`
  and `destroy --sys ALL|PREFIX*`, with one line naming what was left out. `--admin` flips it:
  `ALL`/`PREFIX*` select the admin systems and nothing else, and a target *named* with `--admin`
  must be one, or the batch is refused before any child starts. A name without `--admin` runs
  whatever it is -- it was asked for. The flag is peeked and stripped like `--fail-fast` (it puts
  even one name in batch mode, so the check lives in one place); `types` shows it. Only `create`
  and `destroy` take it: `status`, `stop`, `restart` and `info` over an admin system touch
  nothing, and `purge`/`fetch-bin` have nothing there. Rejected: a per-system flag in the
  descriptor (it is a property of the type, and the store's type is enough to find it).
- The long verbs (`create`, `destroy`, `purge`) take `--latch FILE` so a background run is
  waitable, and their chatty detail goes to `<temp>/tdd-system-<verb>-...` while the console keeps
  to brief progress. A verb that re-dispatches to another toolset's tool hands that child the
  terminal, not the detail log: the child reports the run's ok or error.
- **`create --descriptor-only`** (system and domain) writes the descriptor a create writes and
  stops before provisioning: no container, cloud or SQL call, and a domain create does not look
  at the system's existing entities. It exists for tests that need real descriptors of any type
  (the tabsdata itest fixtures' own tests); every option is resolved as in a real create, so a
  remote type still needs its `<TYPE>__<KEY>` values, fake ones being enough.
- All logic is in `common-systems`; this package exists so the tool has a name, a toolset and a
  requirements file.
