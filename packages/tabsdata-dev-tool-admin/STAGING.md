<!--
Copyright 2026 Tabsdata Inc.
-->

# Cloud staging for Databricks and Snowflake

What an account's administrator sets up once, with `tdd admin`, so the Databricks and Snowflake
connectors can stage parquet in a bucket or container instead of an internal volume or stage:

- **Databricks** reads and writes the bucket through an **external volume**, never with keys. That
  takes a cloud identity Databricks can use (a role, a managed identity or a service account), a
  Unity Catalog **storage credential** over it, an **external location** over the bucket's folder,
  and one external volume per schema. The first three are the account's and are made here; the
  volume is a domain's, made by `tdd domain create` (below).
- **Snowflake** creates a temporary external stage per session. It takes the keys of the
  connection's own location (S3, Azure) and needs nothing here, or a **storage integration**,
  which is the only way for GCS and the keyless way for the other two.

Tabsdata's own access to the bucket is separate: the connection's `staging` location carries
credentials of its own (an access key, an account key, a service-account key), the ones the `s3`,
`azureblob` and `gcs` systems already hold.

Every command below is a `tdd admin` one, so it runs as the administrator of the matching admin
system ([README.md](README.md)). The commands were written from the clouds' and the CLIs'
references and their syntax checked against the CLIs' `--help`; they have **not been run** end to
end yet. Replace every `<...>`.

## What ends up where

| Made once, by the administrator | Where its name goes |
|---|---|
| Cloud identity (role, access connector, service account) and its rights on the bucket | the storage credential or integration; Databricks' also in the `databricks` system, `DATABRICKS__EXTERNAL_ROLE`, for reference only |
| Databricks storage credential and external location | nowhere: Databricks finds them by the volume's URL |
| The external location's URL, and the volume name to use | the `databricks` system: `DATABRICKS__EXTERNAL_LOCATION`, `DATABRICKS__EXTERNAL_VOLUME` |
| Snowflake storage integration | the connection's `staging.storage_integration` |

| Made per domain, by `tdd domain create` | |
|---|---|
| `CREATE EXTERNAL VOLUME <catalog>.<schema>.<EXTERNAL_VOLUME> LOCATION '<EXTERNAL_LOCATION>/<schema>'` | the domain's descriptor gives `EXTERNAL_VOLUME`, `EXTERNAL_VOLUME_URL`, `EXTERNAL_VOLUME_PATH` (the folder's path in the bucket, a connection's `base_path`) and `EXTERNAL_ROLE` |

## Rights, both sides

### Databricks

| Who | On what | Privilege | Why |
|---|---|---|---|
| The storage credential's identity | the bucket's folder | read, write, delete, list | Databricks reads the staged files and writes the exports |
| The user that creates volumes (the `databricks` system's) | the external location | `CREATE EXTERNAL VOLUME` | `CREATE EXTERNAL VOLUME ... LOCATION` |
| | the schema | `CREATE VOLUME`, `USE SCHEMA`, and `USE CATALOG` on its catalog | |
| The connection's user, destination | the volume | `READ VOLUME` | `COPY INTO` and `read_files` from `/Volumes/...` |
| The connection's user, source | the volume | `READ VOLUME`, `WRITE VOLUME` | `INSERT OVERWRITE DIRECTORY '/Volumes/...'` |
| The connection's user, internal volume (no `staging`) | the volume | `READ VOLUME`, `WRITE VOLUME` | the Files API uploads, lists and deletes |
| Tabsdata (the location's own credentials) | the bucket's folder | read, write, delete, list | it writes the staged files, reads the exports, empties its folder |

The connection's user needs no right on the external location or the storage credential: a volume
carries its own.

### Snowflake

| Who | On what | Privilege | Why |
|---|---|---|---|
| The connection's role | the schema | `CREATE STAGE` | the session's temporary stage, internal or external |
| | the schema | `CREATE FILE FORMAT` | the session's temporary parquet format (destination) |
| | the storage integration, when used | `USAGE` | `CREATE STAGE ... STORAGE_INTEGRATION` |
| The integration's identity | the bucket's folder | read, write, delete, list | Snowflake reads the staged files and writes the exports |
| Tabsdata (the location's own credentials) | the bucket's folder | read, write, delete, list | as for Databricks |

Without an integration, Snowflake uses what the connection gives it: the location's access key
for S3, or a one-day SAS token the connector signs with the location's account key for Azure.

## Databricks on AWS: S3

The role trusts Unity Catalog's own role with an external ID, and itself (Databricks requires
storage-credential roles to be self-assuming). The credential is created first, to learn both.

```sh
ACCOUNT_ID='<aws account id>'  BUCKET='<bucket>'  PREFIX='<folder, no slashes at the ends>'
ROLE='tabsdata-dbx-staging'    CREDENTIAL='tabsdata_staging'  LOCATION='tabsdata_staging'

# 1. the storage credential, over a role that does not exist yet
tdd admin databricks storage-credentials create --skip-validation --output json \
  --json "{\"name\": \"${CREDENTIAL}\", \"aws_iam_role\": {\"role_arn\": \"arn:aws:iam::${ACCOUNT_ID}:role/${ROLE}\"}}"
# from the result: aws_iam_role.external_id -> EXTERNAL_ID,
#                  aws_iam_role.unity_catalog_iam_arn -> UC_ROLE_ARN
EXTERNAL_ID='<external_id>'  UC_ROLE_ARN='<unity_catalog_iam_arn>'

# 2. the role, trusting Unity Catalog
cat > trust.json <<EOF
{"Version": "2012-10-17", "Statement": [{
  "Effect": "Allow", "Action": "sts:AssumeRole",
  "Principal": {"AWS": ["${UC_ROLE_ARN}"]},
  "Condition": {"StringEquals": {"sts:ExternalId": "${EXTERNAL_ID}"}}}]}
EOF
tdd admin aws iam create-role --role-name "$ROLE" \
  --assume-role-policy-document file://trust.json

# 3. ... and itself, which it can only once it exists
cat > trust.json <<EOF
{"Version": "2012-10-17", "Statement": [{
  "Effect": "Allow", "Action": "sts:AssumeRole",
  "Principal": {"AWS": ["${UC_ROLE_ARN}", "arn:aws:iam::${ACCOUNT_ID}:role/${ROLE}"]},
  "Condition": {"StringEquals": {"sts:ExternalId": "${EXTERNAL_ID}"}}}]}
EOF
tdd admin aws iam update-assume-role-policy --role-name "$ROLE" \
  --policy-document file://trust.json

# 4. its rights on the folder
cat > policy.json <<EOF
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow",
   "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject",
              "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
   "Resource": "arn:aws:s3:::${BUCKET}/${PREFIX}/*"},
  {"Effect": "Allow",
   "Action": ["s3:ListBucket", "s3:GetBucketLocation", "s3:ListBucketMultipartUploads"],
   "Resource": "arn:aws:s3:::${BUCKET}"},
  {"Effect": "Allow", "Action": "sts:AssumeRole",
   "Resource": "arn:aws:iam::${ACCOUNT_ID}:role/${ROLE}"}]}
EOF
tdd admin aws iam put-role-policy --role-name "$ROLE" \
  --policy-name tabsdata-dbx-staging --policy-document file://policy.json
rm trust.json policy.json

# 5. the external location (this validates the credential: allow IAM a minute to settle)
tdd admin databricks external-locations create "$LOCATION" "s3://${BUCKET}/${PREFIX}" "$CREDENTIAL"

# 6. let the tdd system's user create volumes there
tdd admin databricks grants update external-location "$LOCATION" \
  --json '{"changes": [{"principal": "<the databricks system user>", "add": ["CREATE_EXTERNAL_VOLUME"]}]}'
```

A bucket encrypted with a KMS key also needs `kms:Decrypt`, `kms:Encrypt` and
`kms:GenerateDataKey*` on the key in the policy. The bucket must be in the workspace's region, or
Databricks pays cross-region transfer for every read.

## Azure Databricks: ADLS Gen2

The storage account must have the hierarchical namespace enabled. The identity is an Access
Connector for Azure Databricks (a managed identity); it needs the `databricks` az extension.

```sh
SUBSCRIPTION='<subscription id>'  GROUP='<resource group>'  REGION='<region>'
ACCOUNT='<storage account>'       CONTAINER='<container>'   PREFIX='<folder>'
CONNECTOR='tabsdata-dbx-staging'  CREDENTIAL='tabsdata_staging'  LOCATION='tabsdata_staging'

# 1. the access connector, with a system-assigned identity
tdd admin az databricks access-connector create --subscription "$SUBSCRIPTION" \
  --resource-group "$GROUP" --name "$CONNECTOR" --location "$REGION" \
  --identity-type SystemAssigned
# from the result: id -> CONNECTOR_ID, identity.principalId -> PRINCIPAL_ID
CONNECTOR_ID='<id>'  PRINCIPAL_ID='<identity.principalId>'

# 2. its rights on the storage account (or on the container: append
#    /blobServices/default/containers/$CONTAINER to the scope)
tdd admin az role assignment create --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal --role 'Storage Blob Data Contributor' \
  --scope "/subscriptions/${SUBSCRIPTION}/resourceGroups/${GROUP}/providers/Microsoft.Storage/storageAccounts/${ACCOUNT}"

# 3. the storage credential and the external location
tdd admin databricks storage-credentials create \
  --json "{\"name\": \"${CREDENTIAL}\", \"azure_managed_identity\": {\"access_connector_id\": \"${CONNECTOR_ID}\"}}"
tdd admin databricks external-locations create "$LOCATION" \
  "abfss://${CONTAINER}@${ACCOUNT}.dfs.core.windows.net/${PREFIX}" "$CREDENTIAL"
tdd admin databricks grants update external-location "$LOCATION" \
  --json '{"changes": [{"principal": "<the databricks system user>", "add": ["CREATE_EXTERNAL_VOLUME"]}]}'
```

A storage account behind a firewall must also let the access connector in (its network rules'
resource instances).

## Databricks on Google Cloud: GCS

Databricks makes the service account; the bucket only has to let it in.

```sh
BUCKET='<bucket>'  PREFIX='<folder>'
CREDENTIAL='tabsdata_staging'  LOCATION='tabsdata_staging'

# 1. the storage credential: Databricks answers with the service account it made
tdd admin databricks storage-credentials create --output json \
  --json "{\"name\": \"${CREDENTIAL}\", \"databricks_gcp_service_account\": {}}"
# from the result: databricks_gcp_service_account.email -> SERVICE_ACCOUNT
SERVICE_ACCOUNT='<email>'

# 2. its rights on the bucket
tdd admin gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member "serviceAccount:${SERVICE_ACCOUNT}" --role roles/storage.objectAdmin
tdd admin gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member "serviceAccount:${SERVICE_ACCOUNT}" --role roles/storage.legacyBucketReader

# 3. the external location
tdd admin databricks external-locations create "$LOCATION" "gs://${BUCKET}/${PREFIX}" "$CREDENTIAL"
tdd admin databricks grants update external-location "$LOCATION" \
  --json '{"changes": [{"principal": "<the databricks system user>", "add": ["CREATE_EXTERNAL_VOLUME"]}]}'
```

A workspace takes the storage credential of its own cloud: an IAM role on AWS, a managed identity
on Azure, a Databricks service account on Google Cloud.

## The databricks system and its domains

Add the external location's URL and a volume name to the `DATABRICKS` item, then recreate the
system and its domains:

| Field | Value |
|---|---|
| `external_location` | the external location's URL, or a folder of it: `s3://<bucket>/<prefix>` |
| `external_volume` | the name every domain's external volume gets, such as `tabsdata_external` |
| `external_role` | optional, for reference: the identity behind the storage credential, such as `arn:aws:iam::<aws account id>:role/tabsdata-dbx-staging`; no connection uses it |

```sh
tdd env set --crypto --secrets
tdd system create --type databricks --force     # reads DATABRICKS__EXTERNAL_LOCATION, _VOLUME and _ROLE
tdd domain create ...                           # each schema gets its external volume
```

To use it from the same bucket the `s3` system holds, put the external location inside that
bucket: the connection then takes the volume from the Databricks domain and the bucket's
credentials from the S3 one.

A connection's user other than the system's needs the volume's rights (the table above):

```sql
GRANT READ VOLUME, WRITE VOLUME ON VOLUME <catalog>.<schema>.<volume> TO `<user>`;
```

## Snowflake storage integrations

Only for a `staging` location with `storage_integration`: required for GCS, optional for S3 and
Azure. Run as `ACCOUNTADMIN` (or a role with `CREATE INTEGRATION`).

### S3

```sh
ACCOUNT_ID='<aws account id>'  BUCKET='<bucket>'  PREFIX='<folder>'
ROLE='tabsdata-snow-staging'   INTEGRATION='TABSDATA_S3_STAGING'

tdd admin snow sql -q "CREATE STORAGE INTEGRATION ${INTEGRATION}
  TYPE = EXTERNAL_STAGE STORAGE_PROVIDER = 'S3' ENABLED = TRUE
  STORAGE_AWS_ROLE_ARN = 'arn:aws:iam::${ACCOUNT_ID}:role/${ROLE}'
  STORAGE_ALLOWED_LOCATIONS = ('s3://${BUCKET}/${PREFIX}/')"
tdd admin snow sql -q "DESC INTEGRATION ${INTEGRATION}"
# from the result: STORAGE_AWS_IAM_USER_ARN -> SNOW_USER_ARN,
#                  STORAGE_AWS_EXTERNAL_ID  -> EXTERNAL_ID
SNOW_USER_ARN='<STORAGE_AWS_IAM_USER_ARN>'  EXTERNAL_ID='<STORAGE_AWS_EXTERNAL_ID>'

cat > trust.json <<EOF
{"Version": "2012-10-17", "Statement": [{
  "Effect": "Allow", "Action": "sts:AssumeRole",
  "Principal": {"AWS": "${SNOW_USER_ARN}"},
  "Condition": {"StringEquals": {"sts:ExternalId": "${EXTERNAL_ID}"}}}]}
EOF
cat > policy.json <<EOF
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow",
   "Action": ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject"],
   "Resource": "arn:aws:s3:::${BUCKET}/${PREFIX}/*"},
  {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
   "Resource": "arn:aws:s3:::${BUCKET}",
   "Condition": {"StringLike": {"s3:prefix": ["${PREFIX}/*"]}}}]}
EOF
tdd admin aws iam create-role --role-name "$ROLE" \
  --assume-role-policy-document file://trust.json
tdd admin aws iam put-role-policy --role-name "$ROLE" \
  --policy-name tabsdata-snow-staging --policy-document file://policy.json
rm trust.json policy.json

tdd admin snow sql -q "GRANT USAGE ON INTEGRATION ${INTEGRATION} TO ROLE <the connection's role>"
```

Recreating the integration (`CREATE OR REPLACE`) changes its external ID: update the role's trust
policy afterwards.

### Azure

```sh
TENANT_ID='<tenant id>'  SUBSCRIPTION='<subscription id>'  GROUP='<resource group>'
ACCOUNT='<storage account>'  CONTAINER='<container>'  PREFIX='<folder>'
INTEGRATION='TABSDATA_AZ_STAGING'

tdd admin snow sql -q "CREATE STORAGE INTEGRATION ${INTEGRATION}
  TYPE = EXTERNAL_STAGE STORAGE_PROVIDER = 'AZURE' ENABLED = TRUE
  AZURE_TENANT_ID = '${TENANT_ID}'
  STORAGE_ALLOWED_LOCATIONS = ('azure://${ACCOUNT}.blob.core.windows.net/${CONTAINER}/${PREFIX}/')"
tdd admin snow sql -q "DESC INTEGRATION ${INTEGRATION}"
# from the result: AZURE_CONSENT_URL: open it once in a browser, as a tenant administrator,
#                  and accept; AZURE_MULTI_TENANT_APP_NAME: the part before the underscore is
#                  the name of the service principal the consent creates -> SNOW_APP
SNOW_APP='<application name>'

tdd admin az ad sp list --display-name "$SNOW_APP" --query '[0].id' --output tsv
PRINCIPAL_ID='<the id printed>'
tdd admin az role assignment create --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal --role 'Storage Blob Data Contributor' \
  --scope "/subscriptions/${SUBSCRIPTION}/resourceGroups/${GROUP}/providers/Microsoft.Storage/storageAccounts/${ACCOUNT}/blobServices/default/containers/${CONTAINER}"

tdd admin snow sql -q "GRANT USAGE ON INTEGRATION ${INTEGRATION} TO ROLE <the connection's role>"
```

The consent is the one step with no CLI: it takes a browser and a tenant administrator.

### GCS

```sh
BUCKET='<bucket>'  PREFIX='<folder>'  INTEGRATION='TABSDATA_GCS_STAGING'

tdd admin snow sql -q "CREATE STORAGE INTEGRATION ${INTEGRATION}
  TYPE = EXTERNAL_STAGE STORAGE_PROVIDER = 'GCS' ENABLED = TRUE
  STORAGE_ALLOWED_LOCATIONS = ('gcs://${BUCKET}/${PREFIX}/')"
tdd admin snow sql -q "DESC INTEGRATION ${INTEGRATION}"
# from the result: STORAGE_GCP_SERVICE_ACCOUNT -> SERVICE_ACCOUNT
SERVICE_ACCOUNT='<STORAGE_GCP_SERVICE_ACCOUNT>'

tdd admin gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member "serviceAccount:${SERVICE_ACCOUNT}" --role roles/storage.objectAdmin
tdd admin gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member "serviceAccount:${SERVICE_ACCOUNT}" --role roles/storage.legacyBucketReader

tdd admin snow sql -q "GRANT USAGE ON INTEGRATION ${INTEGRATION} TO ROLE <the connection's role>"
```

## Checking it

```sh
tdd admin databricks external-locations list
tdd admin databricks storage-credentials validate --json \
  '{"storage_credential_name": "<credential>", "url": "<the external location url>"}'
tdd admin databricks volumes list <catalog> <schema>
tdd admin snow sql -q "SHOW STORAGE INTEGRATIONS"
```

## Removing it

```sh
tdd admin databricks external-locations delete <location>      # after its volumes are dropped
tdd admin databricks storage-credentials delete <credential>
tdd admin aws iam delete-role-policy --role-name <role> --policy-name <policy>
tdd admin aws iam delete-role --role-name <role>
tdd admin snow sql -q "DROP STORAGE INTEGRATION <integration>"
```
