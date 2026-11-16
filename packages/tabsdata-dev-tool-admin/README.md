<!--
Copyright 2026 Tabsdata Inc.
-->

# tdd admin

`tdd admin aws|az|gcloud` runs the cloud's CLI as an account's administrator. The administrator is a
cloud admin system -- `adminaws`, `adminazure` or `admingcp` -- created once from its 1Password
item in the vault `dev_admin_cloud` (alias `@admin`), like any other system:

```sh
tdd env set --crypto --secrets --vault @admin   # every item: ADMINAWS__* and so on
tdd system create --type adminaws                           # reads ADMINAWS__* into its descriptor
tdd env unset --secrets                                     # the shell needs them no more

tdd admin aws --status                          # can it reach AWS, and as whom?
tdd admin aws s3 ls                             # any aws command, as that administrator
```

`tdd admin` reads the system's descriptor (so it needs `_TDD_CRYPTO_KEY`, as every system command
does), never the environment. The admin systems hold no domains and take no port slot.

Nothing of your own reaches the CLI: no profile, login or configuration in `~` is read or
written, and what az and gcloud need on disk lives in a scratch folder removed when the command
ends (Ctrl-C and `kill` included). The design is in [DESIGN.md](DESIGN.md). Not supported on
Windows.

This file says how to make each item: what to gather or create in the cloud's web console (step
by step below), how to check the values, and how to file the item.

| System | Item | Fields (secret in bold) |
|---|---|---|
| `adminaws` | `ADMINAWS` | `account_id`, `admin_user`, `access_key_name`, **`access_key`**, **`secret_key`**, `expires_on` |
| `adminazure` | `ADMINAZURE` | `admin_user`, `app_registration_name`, `secret_name`, `tenant_id`, `client_id`, **`secret_value`**, `expires_on` |
| `admingcp` | `ADMINGCP` | `project_id`, `service_account_name`, `organization_id`, `admin_user`, **`secret_json`**, `expires_on` |

`expires_on` is the secret's expiry as `YYYY-MM-DD`, blank when it does not expire. Every item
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

A value on a command line (`--password`, `--key-file`'s path) is visible to other users of the
machine while the call runs: check on a machine of your own.

## File the item

The template is the system's, as for every system; replace every `?`, and make `expires_on` an
empty string when the secret does not expire.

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
tdd env set --crypto --secrets --vault @admin   # ADMINAWS__<FIELD>, ADMINAZURE__..., ADMINGCP__...
tdd system create --type adminaws,adminazure,admingcp       # each reads its own <TYPE>__<FIELD>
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

```sh
tdd admin aws --status        # account and user
tdd admin az --status         # tenant and client (az signs in to a scratch folder every run)
tdd admin gcloud --status        # organization, project and service account
tdd admin aws s3 ls
tdd admin gcloud projects list --filter="parent.id=<organization_id>"
tdd admin aws --sys adminaws_prod iam list-users
```

Every argument after the cloud word is the CLI's, `--help` included, but a leading `--sys NAME`
or `--status`; `--` ends those. aws runs in the environment's region, `us-east-1` when none is
set (the config file, and its region, are not read). az signs in afresh every run, into a scratch
folder: no extensions or defaults of yours carry over.
