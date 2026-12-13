<!--
Copyright 2026 Tabsdata Inc.
-->

# admin

`tdd admin aws|az|gcloud|snow|databricks [--sys NAME] [--status] [ARGS...]`: the cloud's CLI
(`aws`, `az`, `gcloud`, `snow`, the Snowflake CLI, and `databricks`), each subcommand named after
the CLI it runs, run as the administrator a cloud admin system's descriptor holds -- `adminaws`,
`adminazure`, `admingcp`, `adminsnowflake`, `admindatabricks`, or another system of those types. `--status` runs no command: it checks the credentials reach the
cloud and are whose the item says. How to make the accounts and the items: the
[README](README.md).

## Shape

- Toolset `launchers`: common-core only; depends on `deps-launchers`, `common-core`. Entry point
  `admin = tabsdata_dev.tool.admin:main`; `scratch.py` holds the scratch folder and the child.
- `bin-reqs`: `aws`, `az`, `gcloud`, `snow`, `databricks`, all optional -- a machine needs only the CLI of the clouds
  it administers; the one a run uses is checked where it is used. No state: everything written
  lives in a scratch folder for the length of the run.
- Not supported on Windows (refused up front): the signal handling and the lock are Unix's, and
  1Password, which the systems are created from, is not there either.

## Decisions

- **The descriptor, as for every system.** `tdd system create --type adminaws` records the
  credentials once (from the `ADMINAWS__<FIELD>` variables `tdd env set --secrets --vault
  1p:dev_admin_cloud` exports, as for every other type), and every run reads them back with `tdd
  system info --sys NAME --format json` through the dispatcher -- the store is the systems
  toolset's, read with the crypto key; this tool, in another toolset, only asks. Its error (no
  such system, no key) is the run's; a system of another type is refused; a field the CLI needs
  left blank fails naming it and how to recreate the system. `NAME` defaults to the system named
  after the cloud's type, the name `tdd system create --type adminaws` gives it. Rejected:
  reading the variables at run time, which would put the admin secret in every shell that runs
  a command instead of the one that created the system.
- **Nothing of the user's own reaches the CLI.** The child gets this environment without the
  crypto key or any `ADMINAWS__*`/`ADMINAZURE__*`/`ADMINGCP__*`/`ADMINSNOWFLAKE__*`/
  `ADMINDATABRICKS__*` variable left from a create, and per cloud:
  - aws: `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` (and `AWS_ACCOUNT_ID`), the config and
    credentials files `/dev/null`, and whatever else AWS reads before a key dropped (a profile, a
    session token, a role, container credentials). The config file's region goes with it, so the
    environment's region is kept and `us-east-1` is the default: STS and every regional call need
    one.
  - az: `az login --service-principal` into a scratch `AZURE_CONFIG_DIR` -- az takes credentials
    from a login and nothing else. The secret is on that login's command line while it runs (az
    has no other way in); the README says so.
  - gcp: the key in a scratch file (0600) named by `CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE` (gcloud,
    with no `gcloud auth` step) and `GOOGLE_APPLICATION_CREDENTIALS` (client libraries), a scratch
    `CLOUDSDK_CONFIG`, the item's project as the default one; an account, a configuration or an
    impersonation in the environment dropped.
  - snow: a scratch `SNOWFLAKE_HOME` holding the shipped `snow-config.toml`, which names one
    connection, `admin`, the default, and holds no value; the account, user, PAT (the password,
    as the `snowflake` system uses it), role and warehouse are `SNOWFLAKE_CONNECTIONS_ADMIN_<KEY>`
    in the child's environment, which the CLI reads a connection's parameters from -- so the PAT
    is never written. Every `SNOWFLAKE_*` of the user's is dropped first. Rejected: writing the
    values into the config file (a secret on disk, and a template in code) and injecting `-x`
    and options into the user's arguments (not every subcommand takes them).
  - databricks: the workspace and the service principal's OAuth secret as `DATABRICKS_HOST`,
    `DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET`, with `DATABRICKS_AUTH_TYPE=oauth-m2m`
    so the CLI tries no other method; the CLI trades the secret for a short-lived token it keeps
    in memory, so nothing is written. `DATABRICKS_CONFIG_FILE` is `/dev/null` (a `DEFAULT`
    profile in `~/.databrickscfg` would add a host or a token of the user's) and
    `DATABRICKS_CACHE_DIR` a scratch folder (what the CLI learns about a host, no credential).
    Every `DATABRICKS_*` of the user's is dropped first, the `databricks` system's own
    `DATABRICKS__*` with them. `HOST` written without its scheme is https. Rejected: a personal
    access token, which is a person's account and lives until revoked; and `--profile` over a
    written config file (a secret on disk).
- **The scratch folder does not outlive the run.** `tempfile.mkdtemp` (0700) in the system temp
  folder, removed in a `finally`: the command ending or failing, Ctrl-C (which reaches the CLI
  too: it is given a moment to stop, then terminated, then killed) and SIGTERM/SIGHUP, which are
  turned into an exception for the length of the run so the same `finally` runs and the CLI gets
  the signal. Nothing catches SIGKILL, so each folder holds an `flock` its run keeps for its
  whole life, and every run first removes the folders whose lock it can take -- their run is
  gone. Rejected: a pid in the name, which a reused pid fools, and `os.kill(pid, 0)`, which the
  cross-platform rules forbid.
- **`--status` is the check against the cloud** (a create checks presence only, offline):
  aws `sts get-caller-identity`, compared with `ACCOUNT_ID` and `ADMIN_USER` (`:user/<name>`); az
  the login, then `account show`, compared with `TENANT_ID` and `CLIENT_ID`; gcp the key's
  `client_email` against `ADMIN_USER` (offline, first), then `organizations describe
  ORGANIZATION_ID` and `projects describe PROJECT_ID`; snow one query naming the organization,
  account, locator, user and role, compared with `ACCOUNT` (when written `ORG-ACCOUNT`, `_` and
  `-` alike), `ACCOUNT_LOCATOR`, `ADMIN_USER` and `ROLE`; databricks `current-user me`, whose
  user name (a service principal's is its application ID) is compared with `CLIENT_ID` and whose
  display name with `ADMIN_USER` -- and a warning, not an error, when it is not in the
  workspace's `admins` group: the credentials are the item's, they only administer less. A system with an `EXPIRES_ON` gets it
  and the days left in the ok event, and a warning from 14 days before (or after) it. One ok event names the account and the
  identity; a mismatch is an error naming what the credentials reached.
- **The CLI's arguments are its own.** Everything after the cloud word goes to it, `--help`
  included, but a leading `--sys NAME` or `--status`; `--` ends those. Its output is its own, on
  the terminal; a non-zero exit is one error event carrying `status` and exit 1, the launcher
  contract (`launcher.exited`).
