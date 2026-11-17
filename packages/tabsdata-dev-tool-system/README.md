<!--
Copyright 2026 Tabsdata Inc.
-->

# tdd system

External systems for testing, created, inspected and destroyed from one place: `tdd system --help`, and the
[guide](../../docs/tdd-system-domain.md). This file holds the account setup a cloud type needs before
`tdd system create` can attach to it.

## awsglue: preparing the AWS account

`awsglue` is an S3 bucket plus the AWS Glue Data Catalog of the bucket's region. Subscribers write parquet files to
the bucket and register them as tables in the catalog; a tdd domain is a Glue database located at
`s3://<bucket>/<sys_path>/<domain>`. The script below is run once, by an AWS administrator, and prepares everything:

1. the bucket, private, with stale test data expiring after 14 days;
2. the Glue Data Catalog of the region, and its catalog ID;
3. an IAM policy holding exactly what tdd and the product call, and an IAM user with it and an access key (tdd keeps
   static keys in its descriptor, so no role is involved);
4. Lake Formation grants, only when Lake Formation governs the catalog;
5. a check that the new key reaches the bucket and the catalog;
6. `awsglue-1p.json`: the 1Password item `tdd system 1p-template --type awsglue` describes, filled in.

**The catalog.** Every account has one default Glue Data Catalog per region. AWS creates it on first use, so nothing
is provisioned for it: the script makes its first call (`get-databases`), which brings it into being in a fresh
account or region, and records its ID, which is the 12-digit account ID. The ID goes into the item even though
tdd's own account is the default: with `catalog_id` set, every Glue call names the catalog, so the descriptor
says which account it targets and still works from credentials of another account later.

### Run it

Run it in [AWS CloudShell](https://console.aws.amazon.com/cloudshell/) in the target region (bash and AWS CLI v2,
already signed in as the administrator), or anywhere with bash, AWS CLI v2 and an admin profile
(`export AWS_PROFILE=...` first). Change the four values at the top if needed. It is safe to run again: what exists is
kept, and only a new access key is added (IAM allows two per user).

```bash
#!/usr/bin/env bash
set -euo pipefail

REGION=${REGION:-us-west-2}                 # the bucket and the catalog share it
SYS_PATH=${SYS_PATH:-tdd}                   # every domain lives under s3://BUCKET/SYS_PATH/
NAME=${NAME:-tabsdata-dev-awsglue}          # the IAM user and policy
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-tabsdata-dev-awsglue-$ACCOUNT-$REGION}   # globally unique
export AWS_DEFAULT_REGION=$REGION

echo "-> account $ACCOUNT, region $REGION, bucket $BUCKET"

# 1. The bucket: private, SSE-S3 (the default), no versioning, stale test data expiring.
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  if [ "$REGION" = us-east-1 ]; then
    aws s3api create-bucket --bucket "$BUCKET"
  else
    aws s3api create-bucket --bucket "$BUCKET" \
      --create-bucket-configuration LocationConstraint="$REGION"
  fi
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration "{
  \"Rules\": [{\"ID\": \"expire-tdd\", \"Status\": \"Enabled\",
    \"Filter\": {\"Prefix\": \"$SYS_PATH/\"}, \"Expiration\": {\"Days\": 14},
    \"AbortIncompleteMultipartUpload\": {\"DaysAfterInitiation\": 1}}]}"

# 2. The catalog: the region's default Glue Data Catalog. The first call creates it in a
#    fresh account or region; its ID is the account ID.
CATALOG_ID=$ACCOUNT
aws glue get-databases --catalog-id "$CATALOG_ID" --max-results 1 >/dev/null
echo "-> glue catalog $CATALOG_ID in $REGION"

# 3. The policy and the user. Domain names are not predictable (d_<user>_<build>_<domain>,
#    xp's <XP_ID>_...), so Glue is granted on every database of the catalog; S3 only on the bucket.
POLICY_ARN=arn:aws:iam::$ACCOUNT:policy/$NAME
POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {"Sid": "Bucket", "Effect": "Allow",
     "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
     "Resource": "arn:aws:s3:::$BUCKET"},
    {"Sid": "Objects", "Effect": "Allow",
     "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"],
     "Resource": "arn:aws:s3:::$BUCKET/*"},
    {"Sid": "GlueCatalog", "Effect": "Allow",
     "Action": [
       "glue:GetCatalog", "glue:GetCatalogs",
       "glue:GetDatabase", "glue:GetDatabases", "glue:CreateDatabase", "glue:UpdateDatabase",
       "glue:DeleteDatabase",
       "glue:GetTable", "glue:GetTables", "glue:CreateTable", "glue:UpdateTable",
       "glue:DeleteTable", "glue:BatchDeleteTable", "glue:GetTableVersions",
       "glue:GetPartition", "glue:GetPartitions", "glue:CreatePartition",
       "glue:BatchCreatePartition", "glue:BatchDeletePartition"],
     "Resource": [
       "arn:aws:glue:$REGION:$CATALOG_ID:catalog",
       "arn:aws:glue:$REGION:$CATALOG_ID:database/*",
       "arn:aws:glue:$REGION:$CATALOG_ID:table/*/*",
       "arn:aws:glue:$REGION:$CATALOG_ID:userDefinedFunction/*/*"]}
  ]
}
EOF
)
if aws iam get-policy --policy-arn "$POLICY_ARN" >/dev/null 2>&1; then
  # Keep at most five versions: drop the oldest non-default one before adding another.
  OLD=$(aws iam list-policy-versions --policy-arn "$POLICY_ARN" \
    --query 'Versions[?!IsDefaultVersion].VersionId' --output text | awk '{print $NF}')
  [ -n "$OLD" ] && [ "$OLD" != None ] && \
    aws iam delete-policy-version --policy-arn "$POLICY_ARN" --version-id "$OLD"
  aws iam create-policy-version --policy-arn "$POLICY_ARN" \
    --policy-document "$POLICY" --set-as-default >/dev/null
else
  aws iam create-policy --policy-name "$NAME" --policy-document "$POLICY" \
    --description "tdd awsglue: bucket $BUCKET and the Glue catalog of $REGION" >/dev/null
fi
aws iam get-user --user-name "$NAME" >/dev/null 2>&1 || \
  aws iam create-user --user-name "$NAME" >/dev/null
aws iam attach-user-policy --user-name "$NAME" --policy-arn "$POLICY_ARN"
KEYS=$(aws iam create-access-key --user-name "$NAME" \
  --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text)
read -r ACCESS_KEY SECRET_KEY <<< "$KEYS"
echo "-> user $NAME, access key $ACCESS_KEY"

# 4. Lake Formation. IAM alone decides only while new databases default to ALL for
#    IAM_ALLOWED_PRINCIPALS; otherwise the user needs CREATE_DATABASE (a database's creator
#    then holds ALL on it and its tables). Granting needs a data lake administrator.
LF_IAM=$(aws lakeformation get-data-lake-settings --query \
  "length(DataLakeSettings.CreateDatabaseDefaultPermissions[?Principal.DataLakePrincipalIdentifier=='IAM_ALLOWED_PRINCIPALS'])" \
  --output text 2>/dev/null || echo 1)
if [ "$LF_IAM" = 0 ]; then
  echo "-> Lake Formation governs the catalog: granting CREATE_DATABASE"
  aws lakeformation grant-permissions --catalog-id "$CATALOG_ID" \
    --principal DataLakePrincipalIdentifier="arn:aws:iam::$ACCOUNT:user/$NAME" \
    --permissions CREATE_DATABASE --resource '{"Catalog": {}}'
  if aws lakeformation describe-resource --resource-arn "arn:aws:s3:::$BUCKET" >/dev/null 2>&1; then
    aws lakeformation grant-permissions --catalog-id "$CATALOG_ID" \
      --principal DataLakePrincipalIdentifier="arn:aws:iam::$ACCOUNT:user/$NAME" \
      --permissions DATA_LOCATION_ACCESS \
      --resource "{\"DataLocation\": {\"CatalogId\": \"$CATALOG_ID\", \"ResourceArn\": \"arn:aws:s3:::$BUCKET\"}}"
  fi
else
  echo "-> Lake Formation leaves the catalog to IAM: nothing to grant"
fi

# 5. Check with the new key (a new key takes a few seconds to be accepted everywhere).
as_user() {
  env -u AWS_PROFILE -u AWS_SESSION_TOKEN \
    AWS_ACCESS_KEY_ID="$ACCESS_KEY" AWS_SECRET_ACCESS_KEY="$SECRET_KEY" aws "$@"
}
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  if as_user glue get-databases --catalog-id "$CATALOG_ID" --max-results 1 >/dev/null 2>&1 &&
     as_user s3api list-objects-v2 --bucket "$BUCKET" --max-keys 1 >/dev/null 2>&1; then
    echo "-> the new key reaches the bucket and the catalog"; break
  fi
  [ "$i" = 12 ] && { echo "the new key cannot reach the bucket or the catalog" >&2; exit 1; }
  sleep 5
done

# 6. The 1Password item (tdd system 1p-template --type awsglue, filled in).
umask 077
cat > awsglue-1p.json <<EOF
{
  "title": "AWSGLUE",
  "category": "API_CREDENTIAL",
  "fields": [
    {"id": "bucket", "label": "bucket", "type": "STRING", "value": "$BUCKET"},
    {"id": "region", "label": "region", "type": "STRING", "value": "$REGION"},
    {"id": "access_key", "label": "access_key", "type": "CONCEALED", "value": "$ACCESS_KEY"},
    {"id": "secret_key", "label": "secret_key", "type": "CONCEALED", "value": "$SECRET_KEY"},
    {"id": "sys_path", "label": "sys_path", "type": "STRING", "value": "$SYS_PATH"},
    {"id": "catalog_id", "label": "catalog_id", "type": "STRING", "value": "$CATALOG_ID"},
    {"id": "expires", "label": "expires", "type": "DATE", "value": "2099-12-31"}
  ]
}
EOF
echo "-> wrote awsglue-1p.json (holds the secret key: hand it over privately, then delete it)"
```

### What the policy covers

| Who | Calls |
|---|---|
| `tdd system create/status` | `HeadBucket` (`s3:ListBucket`), `glue:GetDatabases` |
| `tdd domain create` | `glue:GetDatabase`, `glue:CreateDatabase`, `s3:ListBucket` |
| `tdd domain destroy`, `tdd system purge` | `glue:GetTables`, `glue:BatchDeleteTable`, `glue:DeleteDatabase`, `s3:DeleteObject` |
| a subscriber (pyiceberg Glue catalog, as tabsdata 1.x) | `s3:PutObject`/`GetObject`/`DeleteObject`, `glue:GetTable`/`CreateTable`/`UpdateTable` |

Glue checks a database action against both the `catalog` and the `database/<name>` ARN, and a table action against
the catalog, the database and the table, so all of them are in the policy. The partition actions serve Hive-style
tables; Iceberg keeps its partitions in its own metadata. If the bucket is ever switched to SSE-KMS with a
customer-managed key, add `kms:Decrypt`, `kms:Encrypt` and `kms:GenerateDataKey` on that key. Databases created before
a Lake Formation grant belong to whoever created them: drop them, or grant `ALL` on each.

### Create the system

With the item from step 6:

```sh
tdd _1p push --vault 1p:dev_xp --entry awsglue-1p.json && rm awsglue-1p.json
tdd env set --crypto --secrets            # exports AWSGLUE__BUCKET, AWSGLUE__REGION, ...
tdd system create --type awsglue          # probes the bucket and the catalog
tdd domain create --sys awsglue --domain glue1
tdd domain info --domain glue1            # GLUE_DATABASE, TABLE_LOCATION, CATALOG_DEFINITION
tdd domain destroy --domain glue1         # drops the database, its tables and its prefix
```

`CATALOG_DEFINITION` holds the `pyiceberg.catalog.load_catalog(**definition)` keywords tabsdata 1.x's
`AWSGlue(definition=...)` took (`type: glue`, `client.*`, `s3.*`, `glue.id`); a table's identifier is
`<GLUE_DATABASE>.<table>`, its location under `TABLE_LOCATION`.

### Tear it down

```bash
tdd system purge --sys awsglue --external-prefix '' --force     # every domain under SYS_PATH
tdd system destroy --sys awsglue                                # forgets the descriptor only
NAME=tabsdata-dev-awsglue; ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
for k in $(aws iam list-access-keys --user-name $NAME --query 'AccessKeyMetadata[].AccessKeyId' --output text); do
  aws iam delete-access-key --user-name $NAME --access-key-id "$k"; done
aws iam detach-user-policy --user-name $NAME --policy-arn arn:aws:iam::$ACCOUNT:policy/$NAME
aws iam delete-user --user-name $NAME
for v in $(aws iam list-policy-versions --policy-arn arn:aws:iam::$ACCOUNT:policy/$NAME \
    --query 'Versions[?!IsDefaultVersion].VersionId' --output text); do
  aws iam delete-policy-version --policy-arn arn:aws:iam::$ACCOUNT:policy/$NAME --version-id "$v"; done
aws iam delete-policy --policy-arn arn:aws:iam::$ACCOUNT:policy/$NAME
aws s3 rb "s3://<bucket>" --force
```
