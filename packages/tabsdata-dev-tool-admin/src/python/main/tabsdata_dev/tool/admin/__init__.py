#
# Copyright 2026 Tabsdata Inc.
#

"""``tdd admin`` -- a cloud's CLI, run as a cloud admin system's administrator.

    tdd admin aws|az|gcloud|snow|databricks [--sys NAME] [--status] [ARGS...]

The credentials are system NAME's descriptor (default: adminaws, adminazure,
admingcp, adminsnowflake, admindatabricks, the system `tdd system create --type
<type>` makes), read through
`tdd system info` -- so the crypto key, as for every descriptor, and nothing
else of the environment. A system of another type, or a field the CLI needs
left blank, fails the run. The CLI runs with them and with nothing of the
user's own: no profile, login or configuration in `~` is read or written.

- aws: the key as AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, the config and
  credentials files /dev/null (a session token, a profile, a role in the
  environment are dropped); the region is the environment's, else us-east-1.
- az: signed in with the service principal into a scratch AZURE_CONFIG_DIR.
- gcp: the key in a scratch file named by CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE
  and GOOGLE_APPLICATION_CREDENTIALS, a scratch CLOUDSDK_CONFIG, the project
  as the default one.
- snow: a scratch SNOWFLAKE_HOME whose config.toml names one connection, filled
  from SNOWFLAKE_CONNECTIONS_ADMIN_* (the PAT as its password), so no secret is
  written; any SNOWFLAKE_* of the user's dropped.
- databricks: the workspace and the service principal's OAuth secret as
  DATABRICKS_HOST/DATABRICKS_CLIENT_ID/DATABRICKS_CLIENT_SECRET, the method
  pinned to oauth-m2m, the config file /dev/null and the cache a scratch
  folder; any DATABRICKS_* of the user's dropped.

Everything written goes to a scratch folder removed on the way out, Ctrl-C and
SIGTERM included (see :mod:`.scratch`). ``--status`` runs no command of the
user's: it checks the credentials reach the cloud, and are whose the item says.
Every argument after the cloud word is the CLI's, but a leading ``--sys NAME``
or ``--status``; ``--`` ends those.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import os
import pathlib
import shutil
import sys

from tabsdata_dev.common.core import cli, launcher, proc, render, resources
from tabsdata_dev.common.core.errors import ToolError
from tabsdata_dev.tool.admin import scratch

NAME = "admin"
DESCRIPTION = (
    "run the aws, az, gcloud, snow or databricks CLI as the administrator of a "
    "cloud admin system (adminaws, adminazure, admingcp, adminsnowflake, "
    "admindatabricks)"
)
NOT_ON_WINDOWS = f"tdd {NAME} is not supported on Windows"
#: The vault the admin systems' items live in, by its alias (1p:dev_admin_cloud):
#: what their create is fed from.
ADMIN_VAULT = "@admin"
#: The variables a sweep of that vault leaves in a shell (`<TYPE>__<FIELD>`,
#: what the admin systems' create reads): the CLI is never handed them.
SWEPT_PREFIXES = (
    "ADMINAWS__",
    "ADMINAZURE__",
    "ADMINGCP__",
    "ADMINSNOWFLAKE__",
    "ADMINDATABRICKS__",
)
PACKAGE = "tabsdata_dev.tool.admin"
#: How near a secret's EXPIRES_ON `--status` starts warning.
EXPIRY_WARN_DAYS = 14
SYSTEM_TOOL = "system"
DEFAULT_REGION = "us-east-1"


@dataclasses.dataclass(frozen=True)
class Cloud:
    word: str  # the word after `tdd admin`: the name of the CLI it adapts
    program: str  # the CLI it runs
    type: str  # the system type; also the default system's name
    required: tuple[str, ...]  # the fields a run needs
    status_required: tuple[str, ...]  # and --status, on top


CLOUDS = {
    c.word: c
    for c in (
        Cloud("aws", "aws", "adminaws", ("ACCESS_KEY", "SECRET_KEY"), ()),
        Cloud("az", "az", "adminazure", ("TENANT_ID", "CLIENT_ID", "SECRET_VALUE"), ()),
        Cloud("gcloud", "gcloud", "admingcp", ("SECRET_JSON",), ("ORGANIZATION_ID",)),
        Cloud(
            "snow",
            "snow",
            "adminsnowflake",
            ("ACCOUNT", "ADMIN_USER", "PAT", "ROLE"),
            (),
        ),
        Cloud(
            "databricks",
            "databricks",
            "admindatabricks",
            ("HOST", "CLIENT_ID", "CLIENT_SECRET"),
            (),
        ),
    )
}

# What could stand in for the admin's credentials, dropped from the child's
# environment: AWS reads these before -- or instead of -- an access key.
AWS_DROPPED = (
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "AWS_SESSION_TOKEN",
    "AWS_SECURITY_TOKEN",
    "AWS_CREDENTIAL_EXPIRATION",
    "AWS_ROLE_ARN",
    "AWS_ROLE_SESSION_NAME",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN",
)
GCP_DROPPED = (
    "CLOUDSDK_ACTIVE_CONFIG_NAME",
    "CLOUDSDK_CORE_ACCOUNT",
    "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE",
    "CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT",
)


def descriptor(system: str) -> dict:
    """System `system`'s descriptor, from `tdd system info --sys NAME --format
    json` -- the systems toolset reads the store, with the crypto key; this
    tool, in another toolset, only asks. Its error is the run's."""
    done = proc.run_tool(
        SYSTEM_TOOL,
        "info",
        "--sys",
        system,
        "--format",
        "json",
        capture_output=True,
        encoding="utf-8",
    )
    events = []
    for line in (done.stdout or "").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    errors = [e.get("message", "") for e in events if e.get("event") == "error"]
    if done.returncode != 0 or errors:
        why = errors[-1] if errors else (done.stderr or "").strip() or "failed"
        raise ToolError(f"cannot read system '{system}': {why}")
    found = [
        d for e in events if e.get("event") == "ok" for d in e.get("descriptors", [])
    ]
    if not found:
        raise ToolError(
            f"cannot read system '{system}': `tdd system info` returned none"
        )
    return found[0]


def admin_values(cloud: Cloud, system: str, info: dict) -> dict[str, str]:
    """The fields of the descriptor, refused when it is another type's."""
    if info.get("system") != cloud.type:
        raise ToolError(
            f"system '{system}' is a {info.get('system')!r} system; "
            f"tdd {NAME} {cloud.word} takes a {cloud.type!r} one"
        )
    return {k: v for k, v in (info.get("meta") or {}).items() if v}


def check_values(
    cloud: Cloud, system: str, values: dict[str, str], *, status: bool
) -> None:
    needed = cloud.required + (cloud.status_required if status else ())
    missing = [f for f in needed if not values.get(f)]
    if missing:
        raise ToolError(
            f"system '{system}' has no {', '.join(missing)}: recreate it "
            f"(`tdd env set --secrets --vault {ADMIN_VAULT}`, then "
            f"`tdd system create --type {cloud.type} --sys {system} --force`)"
        )


#: tdd's own secret: the CLI has no use for the key to every descriptor.
CRYPTO_KEY_ENV = "_TDD_CRYPTO_KEY"


def base_env(environ: dict[str, str]) -> dict[str, str]:
    """The child's environment: this one without the crypto key or any admin
    system's variable left from a create -- the CLI is handed what it needs
    under its own names, and no more."""
    return {
        k: v
        for k, v in environ.items()
        if not k.startswith(SWEPT_PREFIXES) and k != CRYPTO_KEY_ENV
    }


# ------------------------------------------------------------------------ aws


def aws_env(values: dict[str, str], environ: dict[str, str]) -> dict[str, str]:
    env = {k: v for k, v in base_env(environ).items() if k not in AWS_DROPPED}
    env.update(
        AWS_ACCESS_KEY_ID=values["ACCESS_KEY"],
        AWS_SECRET_ACCESS_KEY=values["SECRET_KEY"],
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
    )
    if values.get("ACCOUNT_ID"):
        env["AWS_ACCOUNT_ID"] = values["ACCOUNT_ID"]
    # The config file is not read, so its region is not either: the
    # environment's, else one -- STS and every regional call need one.
    if not env.get("AWS_REGION") and not env.get("AWS_DEFAULT_REGION"):
        env["AWS_DEFAULT_REGION"] = DEFAULT_REGION
    return env


def aws_status(
    exe: str, values: dict[str, str], env: dict[str, str]
) -> tuple[str, dict]:
    done = _captured(
        [exe, "sts", "get-caller-identity", "--output", "json", "--no-cli-pager"], env
    )
    who = json.loads(done.stdout)
    account, arn = who.get("Account", ""), who.get("Arn", "")
    _expect("account", account, values.get("ACCOUNT_ID"))
    user = values.get("ADMIN_USER")
    if user and not arn.endswith(f":user/{user}"):
        raise ToolError(f"the key is {arn}'s, not ADMIN_USER {user!r}'s")
    return f"aws: account {account} as {arn}", {"account": account, "arn": arn}


# ------------------------------------------------------------------------- az


def az_env(environ: dict[str, str], home: pathlib.Path) -> dict[str, str]:
    env = base_env(environ)
    env["AZURE_CONFIG_DIR"] = str(home / "azure")
    return env


def az_login(exe: str, values: dict[str, str], env: dict[str, str]) -> None:
    """Signed in, into the scratch AZURE_CONFIG_DIR: az takes credentials from
    nothing but a login. The secret is an argument -- az has no other way in --
    so it is on this child's command line for as long as the login takes."""
    _captured(
        [
            exe,
            "login",
            "--service-principal",
            "--tenant",
            values["TENANT_ID"],
            "--username",
            values["CLIENT_ID"],
            "--password",
            values["SECRET_VALUE"],
            "--allow-no-subscriptions",
            "--output",
            "none",
        ],
        env,
    )


def az_status(
    exe: str, values: dict[str, str], env: dict[str, str]
) -> tuple[str, dict]:
    done = _captured([exe, "account", "show", "--output", "json"], env)
    account = json.loads(done.stdout)
    tenant = account.get("tenantId", "")
    user = (account.get("user") or {}).get("name", "")
    _expect("tenant", tenant, values.get("TENANT_ID"))
    _expect("client ID", user, values.get("CLIENT_ID"))
    name = values.get("ADMIN_USER") or user
    return f"az: tenant {tenant} as {name} ({user})", {
        "tenant": tenant,
        "client_id": user,
    }


# ------------------------------------------------------------------------ gcp


def gcp_key(values: dict[str, str]) -> dict:
    try:
        key = json.loads(values["SECRET_JSON"])
    except json.JSONDecodeError as exc:
        raise ToolError(f"SECRET_JSON is not JSON: {exc}")
    if not isinstance(key, dict) or key.get("type") != "service_account":
        raise ToolError("SECRET_JSON is not a service account's key")
    return key


def gcp_env(
    values: dict[str, str], environ: dict[str, str], home: pathlib.Path
) -> dict[str, str]:
    gcp_key(values)
    key = scratch.write_secret(home / "key.json", values["SECRET_JSON"])
    env = {k: v for k, v in base_env(environ).items() if k not in GCP_DROPPED}
    env.update(
        CLOUDSDK_CONFIG=str(home / "gcloud"),
        CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE=str(key),
        GOOGLE_APPLICATION_CREDENTIALS=str(key),
    )
    if values.get("PROJECT_ID"):
        env["CLOUDSDK_CORE_PROJECT"] = values["PROJECT_ID"]
    return env


def gcp_status(
    exe: str, values: dict[str, str], env: dict[str, str]
) -> tuple[str, dict]:
    email = gcp_key(values).get("client_email", "")
    _expect("service account", email, values.get("ADMIN_USER"))
    org = values["ORGANIZATION_ID"]
    done = _captured([exe, "organizations", "describe", org, "--format", "json"], env)
    described = json.loads(done.stdout)
    _expect("organization", described.get("name", ""), f"organizations/{org}")
    fields = {"organization": org, "service_account": email}
    message = f"gcp: organization {org} ({described.get('displayName', '')}) as {email}"
    if values.get("PROJECT_ID"):
        project = values["PROJECT_ID"]
        _captured([exe, "projects", "describe", project, "--format", "json"], env)
        fields["project"] = project
        message += f", project {project}"
    return message, fields


# ----------------------------------------------------------------------- snow

#: The connection snow-config.toml names; its values come from the environment.
SNOW_CONNECTION = "ADMIN"
SNOW_KEYS = (
    ("ACCOUNT", "ACCOUNT"),
    ("ADMIN_USER", "USER"),
    ("PAT", "PASSWORD"),
    ("ROLE", "ROLE"),
    ("WAREHOUSE", "WAREHOUSE"),
)
SNOW_QUERY = (
    "select current_organization_name() as org, current_account_name() as name, "
    "current_account() as locator, current_user() as usr, current_role() as role"
)


def snow_env(
    values: dict[str, str], environ: dict[str, str], home: pathlib.Path
) -> dict[str, str]:
    """A scratch SNOWFLAKE_HOME holding the shipped config.toml -- one default
    connection, no value -- and the values as SNOWFLAKE_CONNECTIONS_ADMIN_<KEY>:
    the CLI reads a connection's parameters from those, so the PAT is never
    written. The PAT is the password, as the snowflake system's is."""
    snow_home = home / "snowflake"
    snow_home.mkdir(mode=0o700)
    config = resources.text(PACKAGE, "snow-config.toml")
    scratch.write_secret(snow_home / "config.toml", config)  # snow wants it 0600
    env = {k: v for k, v in base_env(environ).items() if not k.startswith("SNOWFLAKE_")}
    env["SNOWFLAKE_HOME"] = str(snow_home)
    for field, key in SNOW_KEYS:
        if values.get(field):
            env[f"SNOWFLAKE_CONNECTIONS_{SNOW_CONNECTION}_{key}"] = values[field]
    return env


#: Lines snow adds to every failure that say nothing about it.
SNOW_NOISE = (
    "To send feedback",
    "New version of Snowflake CLI",
    "An unexpected exception occurred",
)


def snow_error(text: str) -> str:
    """The line of snow's output that is the error, without its boilerplate."""
    lines = [
        line.strip(" |\u2502")
        for line in text.splitlines()
        if line.strip(" |\u2502") and not any(n in line for n in SNOW_NOISE)
    ]
    return lines[-1] if lines else "no message"


def _rows(text: str) -> list[dict]:
    """`snow sql --format json`'s rows: a list of them, or for several
    statements a list of lists."""
    data = json.loads(text)
    while isinstance(data, list) and data and isinstance(data[0], list):
        data = data[-1]
    return [{str(k).upper(): v for k, v in row.items()} for row in data or []]


def _same(a: str, b: str) -> bool:
    """Snowflake names compare uppercased, `_` and `-` alike (an account name's
    `_` is a `-` in its URL form)."""
    return a.upper().replace("_", "-") == b.upper().replace("_", "-")


def snow_status(
    exe: str, values: dict[str, str], env: dict[str, str]
) -> tuple[str, dict]:
    done = scratch.run(
        [exe, "sql", "-q", SNOW_QUERY, "--format", "json"], env, capture_output=True
    )
    if done.returncode != 0:
        # snow says nothing at all on a failure in any machine format, so the
        # message is asked for again, the way a person would see it.
        again = scratch.run([exe, "sql", "-q", "select 1"], env, capture_output=True)
        raise ToolError(
            f"snow sql failed (status {done.returncode}): "
            f"{snow_error((again.stdout or '') + (again.stderr or ''))}"
        )
    rows = _rows(done.stdout)
    if not rows:
        raise ToolError("snow sql returned no row")
    row = {k: str(v or "") for k, v in rows[0].items()}
    identifier = f"{row['ORG']}-{row['NAME']}"
    checks = [
        ("account", identifier, values.get("ACCOUNT")),
        ("account locator", row["LOCATOR"], values.get("ACCOUNT_LOCATOR")),
        ("user", row["USR"], values.get("ADMIN_USER")),
        ("role", row["ROLE"], values.get("ROLE")),
    ]
    for what, got, want in checks:
        # ACCOUNT may be written as the locator form (xy12345.region): only an
        # ORG-ACCOUNT one is compared with the identifier.
        if what == "account" and want and "-" not in want and "_" not in want:
            continue
        if want and not _same(got, want):
            raise ToolError(
                f"the credentials reach {what} {got!r}, not the item's {want!r}"
            )
    message = f"snow: account {identifier} ({row['LOCATOR']}) as {row['USR']}, role {row['ROLE']}"
    return message, {
        "account": identifier,
        "account_locator": row["LOCATOR"],
        "user": row["USR"],
        "role": row["ROLE"],
    }


# ----------------------------------------------------------------- databricks

#: The one way in: without it the CLI tries every method it knows in turn.
DATABRICKS_AUTH = "oauth-m2m"
#: The workspace group whose members administer it.
DATABRICKS_ADMINS = "admins"


def databricks_host(host: str) -> str:
    """HOST as the CLI wants it: a URL. One written without its scheme (the
    way a browser's address bar shows it) is https."""
    host = host.strip().rstrip("/")
    return host if "://" in host else f"https://{host}"


def databricks_env(
    values: dict[str, str], environ: dict[str, str], home: pathlib.Path
) -> dict[str, str]:
    """The workspace and the service principal's OAuth secret under the CLI's
    own names, the method pinned to them, and no profile: the config file is
    /dev/null (a DEFAULT profile in ~/.databrickscfg would add a token or a
    host of the user's), and every DATABRICKS_* of the user's is dropped --
    the `databricks` system's own DATABRICKS__* with them. The CLI keeps a
    cache of what it learns about a host (no credential); it goes to the
    scratch folder too."""
    env = {
        k: v for k, v in base_env(environ).items() if not k.startswith("DATABRICKS_")
    }
    env.update(
        DATABRICKS_HOST=databricks_host(values["HOST"]),
        DATABRICKS_CLIENT_ID=values["CLIENT_ID"],
        DATABRICKS_CLIENT_SECRET=values["CLIENT_SECRET"],
        DATABRICKS_AUTH_TYPE=DATABRICKS_AUTH,
        DATABRICKS_CONFIG_FILE=os.devnull,
        DATABRICKS_CACHE_DIR=str(home / "databricks"),
    )
    return env


def databricks_error(text: str) -> str:
    """What the CLI said went wrong: its `Error: ...` line, else its last."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith("Error:")]
    said = errors[-1] if errors else (lines[-1] if lines else "no message")
    return said.removeprefix("Error:").strip()


def databricks_status(
    exe: str, values: dict[str, str], env: dict[str, str], out: render.Renderer
) -> tuple[str, dict]:
    """Who the secret signs in as, in that workspace: a service principal's
    user name is its application ID, the client ID. Not being one of the
    workspace's `admins` is a warning, not an error: the credentials are
    whose the item says, they just administer less than the name promises."""
    done = scratch.run(
        [exe, "current-user", "me", "--output", "json"], env, capture_output=True
    )
    if done.returncode != 0:
        raise ToolError(
            f"databricks current-user me failed (status {done.returncode}): "
            f"{databricks_error((done.stderr or '') + (done.stdout or ''))}"
        )
    me = json.loads(done.stdout)
    client, name = me.get("userName", ""), me.get("displayName", "")
    _expect("client ID", client, values.get("CLIENT_ID"))
    _expect("service principal", name, values.get("ADMIN_USER"))
    host = env["DATABRICKS_HOST"]
    groups = [g.get("display", "") for g in me.get("groups") or []]
    admin = DATABRICKS_ADMINS in groups
    if not admin:
        out.warn(
            f"{name or client} is not in the workspace's {DATABRICKS_ADMINS!r} "
            "group: it is not a workspace admin"
        )
    return f"databricks: workspace {host} as {name or client} ({client})", {
        "host": host,
        "client_id": client,
        "service_principal": name,
        "workspace_admin": admin,
    }


def expiry(
    values: dict[str, str], today: datetime.date | None = None
) -> tuple[str, int] | None:
    """(EXPIRES_ON, days left) when the system has a date; None otherwise.
    A date that does not parse is no date: reported, never an error."""
    raw = (values.get("EXPIRES_ON") or "").strip()
    if not raw:
        return None
    try:
        day = datetime.date.fromisoformat(raw[:10])
    except ValueError:
        return raw, 0
    return raw, (day - (today or datetime.date.today())).days


# ----------------------------------------------------------------------- run


def _expect(what: str, got: str, want: str | None) -> None:
    if want and got != want:
        raise ToolError(
            f"the credentials reach {what} {got!r}, not the item's {want!r}"
        )


def _captured(argv: list[str], env: dict[str, str]):
    """A call whose output is ours to read; its failure is the run's error,
    with what the CLI said."""
    done = scratch.run(argv, env, capture_output=True)
    if done.returncode != 0:
        said = (done.stderr or done.stdout or "").strip().splitlines()
        raise ToolError(
            f"{pathlib.Path(argv[0]).name} {argv[1]} failed (status {done.returncode})"
            + (f": {said[-1]}" if said else "")
        )
    return done


def split_leading(args: list[str]) -> tuple[str | None, bool, list[str]]:
    """`--sys NAME` / `--sys=NAME` and `--status` at the head of what follows the
    cloud word, and the rest -- the CLI's. `--` ends the head and is dropped."""
    system, status, rest = None, False, list(args)
    while rest:
        head = rest[0]
        if head == "--":
            rest.pop(0)
            break
        if head == "--status":
            status = True
            rest.pop(0)
        elif head == "--sys" and len(rest) > 1:
            system = rest[1]
            del rest[:2]
        elif head.startswith("--sys="):
            system = head.split("=", 1)[1]
            rest.pop(0)
        else:
            break
    return system, status, rest


def body(args: argparse.Namespace, out: render.Renderer) -> int:
    if sys.platform == "win32":
        raise ToolError(NOT_ON_WINDOWS)
    cloud = CLOUDS[args.cloud]
    system, status, rest = split_leading(args.args)
    system = system or args.sys or cloud.type
    status = status or args.status
    if status and rest:
        raise ToolError(f"--status runs no command; got {' '.join(rest)}")
    values = admin_values(cloud, system, descriptor(system))
    check_values(cloud, system, values, status=status)
    exe = shutil.which(cloud.program)
    if exe is None:
        raise ToolError(f"{cloud.program} is not installed: not found on PATH")
    scratch.sweep()
    environ = dict(os.environ)
    try:
        with scratch.terminable(), scratch.folder() as home:
            if cloud.word == "aws":
                env = aws_env(values, environ)
            elif cloud.word == "az":
                env = az_env(environ, home)
                az_login(exe, values, env)
            elif cloud.word == "snow":
                env = snow_env(values, environ, home)
            elif cloud.word == "databricks":
                env = databricks_env(values, environ, home)
            else:
                env = gcp_env(values, environ, home)
            if status:
                if cloud.word == "databricks":
                    message, fields = databricks_status(exe, values, env, out)
                else:
                    check = {
                        "aws": aws_status,
                        "az": az_status,
                        "gcloud": gcp_status,
                        "snow": snow_status,
                    }[cloud.word]
                    message, fields = check(exe, values, env)
                due = expiry(values)
                if due:
                    fields["expires_on"], fields["days_left"] = due
                    if due[1] < 0:
                        out.warn(f"the secret expired on {due[0]}: renew it")
                    elif due[1] <= EXPIRY_WARN_DAYS:
                        out.warn(
                            f"the secret expires on {due[0]}, in {due[1]} day(s): renew it"
                        )
                    message += f"; expires {due[0]}"
                return out.ok(message, cloud=cloud.word, system=system, **fields)
            done = scratch.run([exe, *rest], env)
    except KeyboardInterrupt:
        out.warn(f"{cloud.program} interrupted")
        return 1
    except scratch.Terminated as exc:
        out.warn(f"{cloud.program} {exc}")
        return 1
    if done.returncode != 0:
        return launcher.exited(out, cloud.program, done.returncode)
    return 0


def configure(p: argparse.ArgumentParser) -> None:
    p.epilog = (
        "Every argument after the cloud word is the CLI's, but a leading --sys NAME "
        "or --status (`--` ends those). The credentials are system NAME's "
        "descriptor, which needs the crypto key; NAME defaults to adminaws, "
        "adminazure, admingcp, adminsnowflake or admindatabricks. Not supported "
        "on Windows.\n\n"
        "examples: tdd admin aws --status\n"
        "          tdd admin aws s3 ls\n"
        "          tdd admin gcloud --sys admingcp_prod projects list"
    )
    p.add_argument(
        "--sys",
        default=None,
        metavar="NAME",
        help="the cloud admin system whose credentials to use (default: the one "
        "named after the cloud's type: adminaws, adminazure, admingcp, "
        "adminsnowflake, admindatabricks)",
    )
    p.add_argument(
        "--status",
        action="store_true",
        help="run no command: check the credentials reach the cloud and are the "
        "item's -- account and user (aws), tenant and client (az), organization, "
        "project and service account (gcloud), account, user and role (snow), "
        "workspace and service principal (databricks); and how near the secret's "
        "expiry is",
    )
    p.add_argument(
        "cloud",
        choices=tuple(CLOUDS),
        help="the CLI to run: aws, az (Azure), gcloud (GCP), snow (Snowflake) or "
        "databricks",
    )
    p.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        metavar="ARGS",
        help="the CLI's arguments, passed on as they are",
    )


def main() -> int:
    return cli.run(NAME, DESCRIPTION, body, configure=configure)


if __name__ == "__main__":
    raise SystemExit(main())
