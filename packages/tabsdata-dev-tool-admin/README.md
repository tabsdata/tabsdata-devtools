<!--
Copyright 2026 Tabsdata Inc.
-->

# tdd admin

`tdd admin aws|az|gcloud|snow|databricks` runs the cloud's CLI as an account's administrator; each
subcommand is named after the CLI it runs (`snow` is the Snowflake CLI). The administrator is a
cloud admin system -- `adminaws`, `adminazure`, `admingcp`, `adminsnowflake` or `admindatabricks`
-- created once from its
1Password item in the vault `dev_admin_cloud` (alias `@admin`), like any other system:

```sh
tdd env set --crypto --secrets --vault @admin   # every item: ADMINAWS__* and so on
tdd system create --type adminaws               # reads ADMINAWS__* into its descriptor
tdd env unset --secrets                         # the shell needs them no more

tdd admin aws --status                          # can it reach AWS, and as whom?
tdd admin aws s3 ls                             # any aws command, as that administrator
```

`tdd admin` reads the system's descriptor (so it needs `_TDD_CRYPTO_KEY`, as every system command
does), never the environment. The admin systems hold no domains and take no port slot.

Nothing of your own reaches the CLI: no profile, login or configuration in `~` is read or
written, and what az, gcloud, snow and databricks need on disk lives in a scratch folder removed when the
command ends (Ctrl-C and `kill` included). The design is in [DESIGN.md](DESIGN.md). Not supported on
Windows.

This file says how to make each item: what to gather or create in the cloud's web console (step
by step below), how to check the values, and how to file the item.

| System | Item | Fields (secret in bold) |
|---|---|---|
| `adminaws` | `ADMINAWS` | `account_id`, `admin_user`, `access_key_name`, **`access_key`**, **`secret_key`**, `expires_on` |
| `adminazure` | `ADMINAZURE` | `admin_user`, `app_registration_name`, `secret_name`, `tenant_id`, `client_id`, **`secret_value`**, `expires_on` |
| `admingcp` | `ADMINGCP` | `project_id`, `service_account_name`, `organization_id`, `admin_user`, **`secret_json`**, `expires_on` |
| `adminsnowflake` | `ADMINSNOWFLAKE` | `account`, `account_locator`, `admin_user`, `pat_name`, **`pat`**, `role`, `warehouse`, `expires_on` |
| `admindatabricks` | `ADMINDATABRICKS` | `host`, `admin_user`, `client_id`, **`client_secret`**, `expires_on` |

`expires_on` is the secret's expiry as `YYYY-MM-DD`, blank when it does not expire -- required
for Snowflake, whose PAT always does; `tdd admin <cli> --status` warns from 14 days before it. Every item
also carries 1Password's own `expires` field (`2099-12-31` by default), which tdd never reads;
set it to the same date if you want 1Password to flag it.

## AWS

You need a console sign-in that can manage IAM in the target account (the root user, or a user or
role with `AdministratorAccess`).

1. **`account_id`.** Sign in to <https://console.aws.amazon.com/>. Open the account menu at the
   top right: **Account ID** is the 12-digit number there. Copy it without the dashes.
2. **`admin_user`.** Open **IAM** > **Users** > **Create user**.
   - User name: `tabsdata-dev-admin` -- the field's value. Leave **Provide user access to the AWS
     Management Console** unchecked: the user is for the CLI only.
   - **Set permissions**: **Attach policies directly**, check **AdministratorAccess**. **Create
     user**.
3. **`access_key_name`, `access_key`, `secret_key`.** Open the user > **Security credentials** >
   **Access keys** > **Create access key**.
   - Use case: **Command Line Interface (CLI)**; check the confirmation; **Next**.
   - **Description tag value**: `tdd-admin` -- `access_key_name`, the name IAM lists the key under.
     **Create access key**.
   - Copy **Access key** (`AKIA...`, `access_key`) and **Secret access key** (`secret_key`), or
     **Download .csv file**. The secret is shown this once.
4. **`expires_on`**: blank. An access key does not expire; set a date only if your rotation
   policy gives it one.

A session token belongs to temporary credentials (SSO, assumed roles) and expires within hours:
it never goes in the item, and `tdd admin aws` drops one from the environment. If the account is
in an AWS Organization, a service control policy can still deny actions to this user.

**Check the values** before filing them: one call handed every value and nothing else. `env -i`
starts the CLI with an empty environment (only `PATH`, to find it); the config and credentials
files are `/dev/null`. The AWS CLI takes no access key as an option, so the key is set on this one
call only. `--no-cli-pager`: the CLI pipes output through `less`, which an empty environment
cannot drive; the braces in `${ACCOUNT_ID}:user` matter, since zsh reads `$ACCOUNT_ID:u` as a
modifier.

```sh
ACCOUNT_ID='<account_id>' ADMIN_USER='<admin_user>'
ACCESS_KEY='<access_key>' SECRET_KEY='<secret_key>'
env -i PATH="$PATH" AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \
  AWS_ACCESS_KEY_ID="$ACCESS_KEY" AWS_SECRET_ACCESS_KEY="$SECRET_KEY" \
  aws sts get-caller-identity --region us-east-1 --query Arn --output text --no-cli-pager
echo "expected: arn:aws:iam::${ACCOUNT_ID}:user/${ADMIN_USER}"
```

## Azure

You need a Microsoft Entra account that can create app registrations (Application Administrator
or Global Administrator) and assign roles on the subscriptions (Owner or User Access
Administrator).

1. **`tenant_id`.** Sign in to <https://portal.azure.com/>. **Microsoft Entra ID** > **Overview**:
   copy **Tenant ID**.
2. **`app_registration_name`, `client_id`.** **Microsoft Entra ID** > **App registrations** > **New
   registration**.
   - Name: `tabsdata-dev-admin` -- `app_registration_name`. Supported account types: **Accounts in
     this organizational directory only (Single tenant)**. No redirect URI. **Register**.
   - On the app's **Overview**, copy **Application (client) ID** -- `client_id`.
3. **`admin_user`.** The service principal the app signs in as: **Microsoft Entra ID** >
   **Enterprise applications** > search the app > its **Name** (the app registration's name
   unless renamed). It is the identity role assignments and sign-in logs show.
4. **`secret_name`, `secret_value`, `expires_on`.** The app > **Certificates & secrets** >
   **Client secrets** > **New client secret**.
   - Description: `tdd-admin` -- `secret_name`. Expires: the longest your policy allows (24 months
     at most). **Add**.
   - Copy the **Value** column -- `secret_value` -- not **Secret ID**. It is shown this once.
   - The **Expires** column is `expires_on`.
5. **Admin rights.** A service principal has none until given a role. For every subscription it
   must administer: **Subscriptions** > the subscription > **Access control (IAM)** > **Add** >
   **Add role assignment**.
   - **Privileged administrator roles** > **Owner** > **Next**.
   - **Assign access to**: **User, group, or service principal** > **Select members** > search
     `tabsdata-dev-admin` > **Select** > **Next**.
   - **Conditions**: **Allow user to assign all roles (highly privileged)** > **Review + assign**.

   For every subscription at once, assign it on the **Tenant Root Group** instead (**Management
   groups** > **Tenant Root Group** > **Access control (IAM)**, same steps); your own account
   first needs **Microsoft Entra ID** > **Properties** > **Access management for Azure
   resources** > **Yes** (set it back afterwards). To manage Entra itself too, add a directory
   role: **Microsoft Entra ID** > **Roles and administrators** > **Application Administrator**
   (or **Global Administrator**) > **Add assignments** > `tabsdata-dev-admin`.

**Check the values**: `az login` takes them as options, into a temporary configuration folder
removed after, so `~/.azure` is neither read nor written.

```sh
TENANT_ID='<tenant_id>' CLIENT_ID='<client_id>' SECRET_VALUE='<secret_value>'
cfg="$(mktemp -d)"
env -i PATH="$PATH" AZURE_CONFIG_DIR="$cfg" \
  az login --service-principal --tenant "$TENANT_ID" \
    --username "$CLIENT_ID" --password "$SECRET_VALUE" --allow-no-subscriptions \
    --query '[0].{tenant: tenantId, user: user.name, type: user.type}'
rm -rf "$cfg"
echo "expected: tenant $TENANT_ID, user $CLIENT_ID, type servicePrincipal"
```

`AADSTS7000215` is a wrong secret (the Secret ID copied instead of its Value); `AADSTS7000222`,
an expired one; `AADSTS700016`, a client ID not in that tenant.

## GCP

You need a Google Cloud account with **Organization Administrator** on the organization, and
**Organization Policy Administrator** if key creation is blocked (step 5).

1. **`organization_id`.** Sign in to <https://console.cloud.google.com/>. Open the resource picker
   at the top, **All** tab: the organization's row shows its **ID**, a number.
2. **`project_id`.** The project the service account lives in -- its rights can still reach the
   whole organization. Select the organization in the picker, **New project**: name
   `tabsdata-admin`, location the organization; **Create**. Its **Project ID** (the picker shows
   it) is the field. Use an existing admin project if there is one.
3. **`service_account_name`, `admin_user`.** With that project selected: **IAM & Admin** >
   **Service Accounts** > **Create service account**.
   - Name: `tabsdata-dev-admin` -- `service_account_name`. **Create and continue**; skip the
     project roles; **Done**.
   - Its email, `tabsdata-dev-admin@<project_id>.iam.gserviceaccount.com`, is `admin_user`.
4. **Admin rights.** Select the organization in the picker: **IAM & Admin** > **IAM** > **Grant
   access** > **New principals**: the service account's email. Roles: **Organization
   Administrator** (it can grant itself anything else), **Folder Admin**, **Project Creator**,
   and **Billing Account User** if it must link projects to billing. **Save**.
5. **`secret_json`, `expires_on`.** Back in the project: **IAM & Admin** > **Service Accounts** >
   `tabsdata-dev-admin` > **Keys** > **Add key** > **Create new key** > **JSON** > **Create**. The
   downloaded `.json` file, the whole document, is `secret_json`; it cannot be downloaded again.
   `expires_on` is blank unless the organization sets key expiry
   (`iam.serviceAccountKeyExpiryHours`): then the key's **Expiration date** on the **Keys** tab.

   If key creation is disabled, the organization enforces `iam.disableServiceAccountKeyCreation`
   (on by default in organizations created since May 2024). Select the organization (or only the
   admin project): **IAM & Admin** > **Organization Policies** > **Disable service account key
   creation** > **Manage policy** > **Override parent's policy** > **Enforcement: Off** > **Set
   policy**. Create the key, then consider turning it back on.

**Check the values**: gcloud takes the key file and the account as options, into a temporary
configuration folder removed after, so `~/.config/gcloud` is neither read nor written.
`activate-service-account` refuses a key whose `client_email` is not `ADMIN_USER`; the second
call checks the organization and the rights on it.

```sh
ORGANIZATION_ID='<organization_id>' ADMIN_USER='<admin_user>'
KEY_FILE='<path to the downloaded JSON key>'
cfg="$(mktemp -d)"
env -i PATH="$PATH" CLOUDSDK_CONFIG="$cfg" \
  gcloud auth activate-service-account "$ADMIN_USER" --key-file="$KEY_FILE" --quiet
env -i PATH="$PATH" CLOUDSDK_CONFIG="$cfg" \
  gcloud organizations describe "$ORGANIZATION_ID" --account="$ADMIN_USER" \
    --format='value(name, displayName)'
rm -rf "$cfg"
echo "expected: organizations/$ORGANIZATION_ID and its display name"
```

## Snowflake

The administrator is a user of its own, `TDD_ADMIN`, of type `SERVICE` (no password, no MFA: it
signs in with its PAT only), granted `ACCOUNTADMIN`. Snowflake lets a service user *create* a PAT
only while it is under a network policy listing real addresses: a rule allowing every address
(`0.0.0.0/0`) is refused then, and so was an authentication policy waiving the requirement
(`PAT_POLICY = (NETWORK_POLICY_EVALUATION = ENFORCED_NOT_REQUIRED)`) when tried. *Using* the PAT
takes the allow-all rule. So the scripts create the PAT under your address, and the rule is
widened afterwards for use from anywhere (below).

Run the scripts as `ACCOUNTADMIN` in a Snowsight SQL worksheet (<https://app.snowflake.com> >
**Projects** > **Worksheets** > **+** > **SQL Worksheet**, role `ACCOUNTADMIN`). Script 1 can go
in one **Run All** (Cmd/Ctrl+Shift+Enter). Run script 2 **one statement at a time** (select it,
Cmd/Ctrl+Enter) and read each result: Run All can carry on past a failed statement, and a network
policy that was never attached shows up only as the PAT's "Network Policy is required".

**1. Clean up** -- everything an earlier attempt may have left; every statement is `IF EXISTS`:

```sql
USE ROLE ACCOUNTADMIN;
DROP USER IF EXISTS TDD_ADMIN;                    -- removes its PATs, detaches its policies
DROP NETWORK POLICY IF EXISTS TDD_ADMIN_NETWORK;
DROP DATABASE IF EXISTS TDD_ADMIN_POLICIES;       -- its network rule goes with it
```

**2. Create** -- put in `VALUE_LIST` the public address of every machine that will run `tdd admin
snow` (`curl -s https://checkip.amazonaws.com` prints this one's), and copy `token_secret` from the
result: it is shown this once.

```sql
USE ROLE ACCOUNTADMIN;

-- the admin user: SERVICE = no password, no MFA, PAT (or key pair) only
CREATE USER TDD_ADMIN
  TYPE = SERVICE
  DEFAULT_ROLE = ACCOUNTADMIN
  COMMENT = 'administrator for tdd admin snow';
GRANT ROLE ACCOUNTADMIN TO USER TDD_ADMIN;

-- a service user's PAT needs a network policy listing where it may be used from
CREATE DATABASE TDD_ADMIN_POLICIES COMMENT = 'network rule and policy of TDD_ADMIN';
CREATE NETWORK RULE TDD_ADMIN_POLICIES.PUBLIC.TDD_ADMIN_IPS
  MODE = INGRESS TYPE = IPV4
  VALUE_LIST = ('203.0.113.10/32');               -- EDIT: your public IPs
CREATE NETWORK POLICY TDD_ADMIN_NETWORK
  ALLOWED_NETWORK_RULE_LIST = ('TDD_ADMIN_POLICIES.PUBLIC.TDD_ADMIN_IPS')
  COMMENT = 'where TDD_ADMIN may sign in from';
ALTER USER TDD_ADMIN SET NETWORK_POLICY = TDD_ADMIN_NETWORK;

-- check before the PAT: value TDD_ADMIN_NETWORK, level USER
SHOW PARAMETERS LIKE 'NETWORK_POLICY' IN USER TDD_ADMIN;

-- the PAT, restricted to the admin role, LAST: copy token_secret from this result
ALTER USER TDD_ADMIN ADD PROGRAMMATIC ACCESS TOKEN TDD_ADMIN_PAT
  ROLE_RESTRICTION = 'ACCOUNTADMIN'
  DAYS_TO_EXPIRY = 365
  COMMENT = 'tdd admin snow';
-- result: token_name -> pat_name, token_secret -> pat
```

**3. The item's other values** -- two queries, run separately:

```sql
-- account (what the CLI connects with), account_locator (the account's ID)
SELECT CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME() AS account,
       CURRENT_ACCOUNT()                                              AS account_locator;
```

```sql
-- pat_name = name, role = role_restriction, expires_on = the date of expires_at
SHOW USER PROGRAMMATIC ACCESS TOKENS FOR USER TDD_ADMIN;
```

With `admin_user` `TDD_ADMIN` and `pat` the `token_secret`, that fills the `ADMINSNOWFLAKE` item;
`warehouse` is optional, a warehouse for commands that need compute (an admin's `SHOW` and
`CREATE` do not).

**Another address later**: list them all again (the PAT keeps working; only where it may be used
from changes):

```sql
ALTER NETWORK RULE TDD_ADMIN_POLICIES.PUBLIC.TDD_ADMIN_IPS
  SET VALUE_LIST = ('203.0.113.10/32', '198.51.100.7/32');
```

**Missed the secret, or renewing the PAT** before `expires_on`: rotate it, running the statement
on its own (Cmd/Ctrl+Enter with it selected) so its result is the one shown. It gives a new
`token_secret` and a new expiry under the same name -- run script 3 again for `expires_on` -- and
`EXPIRE_ROTATED_TOKEN_AFTER_HOURS = 0` ends the old secret at once. A rotation does not check the
network policy. File the new secret and recreate the system.

```sql
ALTER USER TDD_ADMIN ROTATE PROGRAMMATIC ACCESS TOKEN TDD_ADMIN_PAT
  EXPIRE_ROTATED_TOKEN_AFTER_HOURS = 0;
```

**From any address** -- after script 2, widen the rule; the PAT then works from anywhere (tried:
`tdd admin snow --status` with only `0.0.0.0/0` in the rule). It is an administrator's token, so
anyone holding it has `ACCOUNTADMIN` from any network until it expires or is removed.

```sql
ALTER NETWORK RULE TDD_ADMIN_POLICIES.PUBLIC.TDD_ADMIN_IPS SET VALUE_LIST = ('0.0.0.0/0');
```

A rotation does not check the network policy (Snowflake's documentation says so), so renewing the
PAT needs nothing else. A *new* PAT does: put your address back in the rule before script 2's `ADD
PROGRAMMATIC ACCESS TOKEN`, then widen it again.

**Check the values**: `snow -x` (a temporary connection) takes them as options, with a temporary
`SNOWFLAKE_HOME`, removed after, so no `config.toml` or connection of yours is read.

```sh
ACCOUNT='<account>' ADMIN_USER='<admin_user>' PAT='<pat>' ROLE='<role>'
cfg="$(mktemp -d)"
env -i PATH="$PATH" SNOWFLAKE_HOME="$cfg" \
  snow sql -x --account "$ACCOUNT" --user "$ADMIN_USER" --password "$PAT" --role "$ROLE" \
    -q "select current_account() as locator, current_user() as usr, current_role() as role"
rm -rf "$cfg"
echo "expected: the account locator, $ADMIN_USER, $ROLE"
```

"Network policy is required" is the user without a network policy, or this address not in it;
"Incorrect username or password" a wrong user or PAT (or one that expired).

## Databricks

The administrator is a service principal of its own, `tabsdata-dev-admin`, signing in with an
OAuth secret (machine-to-machine): no person's account, and no personal access token. You need
to be an account admin (to create it) and an admin of the workspace (to add it there). The
console's labels move between releases; the steps are these.

1. **`host`.** The workspace's URL, as the browser shows it when you are in the workspace:
   `https://dbc-xxxxxxxx-xxxx.cloud.databricks.com` (AWS), `https://adb-....azuredatabricks.net`
   (Azure) or `https://....gcp.databricks.com` (GCP). No path after the host.
2. **`admin_user`, `client_id`.** In the account console (<https://accounts.cloud.databricks.com>
   on AWS): **User management** > **Service principals** > **Add service principal**, name
   `tabsdata-dev-admin` -- `admin_user`. Open it: its **Application ID** is `client_id`.
3. **`client_secret`, `expires_on`.** The service principal > **Secrets** > **Generate secret**,
   with the longest lifetime your policy allows (two years at most). Copy the **Secret** --
   `client_secret`; it is shown this once. `expires_on` is the day the lifetime ends.
4. **Admin rights.** A service principal has none until given them:
   - the workspace: in the workspace, **Settings** > **Identity and access** > **Service
     principals** > **Add service principal** > `tabsdata-dev-admin`; then **Groups** > `admins`
     > **Add members** > `tabsdata-dev-admin`. `tdd admin databricks --status` warns when it is
     not in `admins`.
   - Unity Catalog: a workspace admin does not own the catalogs. To grant on every catalog, make
     it a metastore admin: account console > **Catalog** > the metastore > **Metastore Admin** >
     **Edit** (a group it belongs to, or itself). To administer one catalog only, make it that
     catalog's owner instead.

**Check the values**: the CLI takes them from its environment, with no config file, so no profile
of yours is read. A service principal's `userName` is its application ID.

```sh
HOST='<host>' CLIENT_ID='<client_id>' CLIENT_SECRET='<client_secret>'
cfg="$(mktemp -d)"
env -i PATH="$PATH" HOME="$cfg" DATABRICKS_CONFIG_FILE=/dev/null DATABRICKS_CACHE_DIR="$cfg" \
  DATABRICKS_AUTH_TYPE=oauth-m2m DATABRICKS_HOST="$HOST" \
  DATABRICKS_CLIENT_ID="$CLIENT_ID" DATABRICKS_CLIENT_SECRET="$CLIENT_SECRET" \
  databricks current-user me --output json
rm -rf "$cfg"
echo "expected: userName $CLIENT_ID, displayName the service principal's name, a group 'admins'"
```

`invalid_client` ("Client authentication failed") is a wrong client ID or secret, or one that
expired, or a service principal that was never added to that workspace.

A value on a command line (az's and snow's `--password`, gcloud's `--key-file` path) is visible to
other users of the machine while the call runs: check on a machine of your own.

## File the item

The template is the system's, as for every system; replace every `?`, and make `expires_on` an
empty string when the secret does not expire (Snowflake's and Databricks's always do;
Snowflake's `warehouse` may be empty).

```sh
tdd system 1p-template --type adminaws > adminaws.json
# edit adminaws.json
tdd _1p push --vault @admin --entry adminaws.json && rm adminaws.json
```

The GCP key is a JSON document inside a JSON string. Let jq embed the downloaded file, and take
`admin_user`, `project_id` and `service_account_name` from it:

```sh
tdd system 1p-template --type admingcp \
  | tdd jq --rawfile key ~/Downloads/<project>-<id>.json --arg org '<organization_id>' '
      ($key | fromjson) as $k
      | (.fields[] | select(.id == "secret_json") | .value) = $key
      | (.fields[] | select(.id == "admin_user") | .value) = $k.client_email
      | (.fields[] | select(.id == "project_id") | .value) = $k.project_id
      | (.fields[] | select(.id == "service_account_name") | .value) = ($k.client_email | split("@")[0])
      | (.fields[] | select(.id == "organization_id") | .value) = $org
      | (.fields[] | select(.id == "expires_on") | .value) = ""' \
  | tdd _1p push --vault @admin --entry -
rm ~/Downloads/<project>-<id>.json
```

Delete every file holding a secret once the item is filed: the AWS CSV, the GCP key, a filled
template.

## Create the system

```sh
tdd env set --crypto --secrets --vault @admin   # ADMINAWS__<FIELD>, ADMINAZURE__..., ...
tdd system create --type adminaws,adminazure,admingcp,adminsnowflake,admindatabricks   # each its own <TYPE>__<FIELD>
tdd env unset --secrets
```

As for every system: `--secrets` exports each item of the vault as `<TITLE>__<FIELD>`, and
`system create` reads `<TYPE>__<FIELD>`. `admingcp` also checks its key against `admin_user`
there. To replace the credentials (a rotated key), file the new item and run the same three
commands with `tdd system create --force`. The sweep puts every admin secret of the vault in the
shell, so unset them as soon as the systems exist; `tdd admin` never reads them.

**Another account of the same cloud** is another system: title its item, say, `ADMINAWS_PROD`, and
create it with `tdd system create --type adminaws --sys adminaws_prod --env-prefix ADMINAWS_PROD`;
then `tdd admin aws --sys adminaws_prod`.

## Use it

What to create with these administrators so the Databricks and Snowflake connectors can stage in a
bucket or container (roles, storage credentials, external locations, storage integrations), and
the rights each side needs, is in [STAGING.md](STAGING.md).


```sh
tdd admin aws --status        # account and user
tdd admin az --status         # tenant and client (az signs in to a scratch folder every run)
tdd admin gcloud --status     # organization, project and service account
tdd admin snow --status       # account, locator, user and role, and the PAT's days left
tdd admin databricks --status # workspace and service principal, and whether it is a workspace admin
tdd admin aws s3 ls
tdd admin gcloud projects list --filter="parent.id=<organization_id>"
tdd admin aws --sys adminaws_prod iam list-users
tdd admin snow sql -q "show users"
tdd admin databricks catalogs list
tdd admin databricks grants update catalog <catalog> --json \
  '{"changes": [{"principal": "<user or group>", "add": ["USE_CATALOG", "USE_SCHEMA", "CREATE_SCHEMA"]}]}'
```

Every argument after the cloud word is the CLI's, `--help` included, but a leading `--sys NAME`
or `--status`; `--` ends those. aws runs in the environment's region, `us-east-1` when none is
set (the config file, and its region, are not read). az signs in afresh every run, into a scratch
folder: no extensions or defaults of yours carry over. snow runs with one connection, `admin`, the
default: no connection of yours is there, and `-c`/`--connection` names nothing else. databricks
runs against the system's workspace only: no profile of yours is there (`--profile` names
nothing), and `databricks account ...` commands, which go to the account console's host, are not
this system's.
