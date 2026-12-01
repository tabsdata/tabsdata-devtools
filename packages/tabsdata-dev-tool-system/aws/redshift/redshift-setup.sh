#!/usr/bin/env bash
#
# Copyright 2026 Tabsdata Inc.
#

# Creates what the redshiftprovisioned and redshiftserverless systems attach to,
# in one AWS account and region (eu-west-1 by default), every AWS call made with
# `tdd admin aws`: as the administrator the adminaws system holds, nothing of
# the caller's own AWS configuration involved.
#
#   0. by default, the bucket, region and access key of an existing tdd system
#      (FROM_SYS, `s3`): read from its descriptor, and the IAM user owning the
#      key looked up, so nothing of the bucket's or the key's is created;
#   1. without one (FROM_SYS=''), the staging bucket, private, stale test data
#      expiring after 14 days;
#   2. the COPY role (redshift and redshift-serverless may assume it), reading
#      the staging prefix;
#   3. a security group in the default VPC opening 5439 to ALLOW_CIDR, and a
#      cluster subnet group over the default VPC's subnets;
#   4. the provisioned cluster: one NODE_TYPE node, publicly accessible, the
#      COPY role attached and its default;
#   5. the serverless namespace and workgroup: BASE_RPU, publicly accessible,
#      the COPY role attached and its default;
#   6. the policy (access-key-policy.json), attached to the IAM user owning
#      FROM_SYS's key -- or, without FROM_SYS, a new IAM user with a new key;
#   7. the two 1Password items, filled in: redshiftprovisioned-1p.json and
#      redshiftserverless-1p.json in OUT.
#
# MFA: when the admin user has an MFA device, the script asks for a code first
# and runs in that session (redshift-aws.sh says why and how; MFA=off skips it).
#
# Run it with bash, the tdd dir initialized, the crypto key set and the adminaws
# system created (`tdd admin aws --status` answers); it sources tdd-source.sh
# itself, and needs jq. Safe to run again: what exists is kept, the admin
# passwords are only in the items written the first time (keep them), and
# without FROM_SYS a new access key is added (IAM allows two per user). Not for
# Windows: `tdd admin` is not supported there.
#
#   ./redshift-setup.sh                               # s3's bucket, region and key
#   FROM_SYS= REGION=eu-west-1 ./redshift-setup.sh    # a bucket and a user of its own

set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck disable=SC1091
. "${TDD_DIR:-$HOME/.tdd}/tdd-source.sh"
set -u

FROM_SYS=${FROM_SYS-s3}                 # the tdd system whose bucket, region and key to use; '' for none
REGION=${REGION:-eu-west-1}             # FROM_SYS's when there is one
ADMIN_SYS=${ADMIN_SYS:-adminaws}        # the adminaws system to run as
NAME=${NAME:-tabsdata-dev-redshift}     # policy, groups, cluster, namespace, workgroup (and the user without FROM_SYS)
ROLE=${ROLE:-$NAME-copy}                # the COPY role
# Staging root; each system sits in SYS_PATH/<deployment>. Beside FROM_SYS's own
# root, never under it: that system's purge would take it for a domain.
SYS_PATH=${SYS_PATH:-redshift}
DB=${DB:-dev}                           # the database tdd connects to
ADMIN_USER=${ADMIN_USER:-tdd_admin}     # the superuser of the cluster and the namespace
# DC2 is retired (no new cluster since 2025-05): ra3.large single-node is the
# smallest node a cluster can be created with.
NODE_TYPE=${NODE_TYPE:-ra3.large}
BASE_RPU=${BASE_RPU:-4}                 # the smallest serverless base capacity
ALLOW_CIDR=${ALLOW_CIDR:-}              # who reaches 5439; default: this machine's public IP
OUT=${OUT:-$PWD}                        # where the two 1Password items are written

. "$here/redshift-aws.sh"
start_session

# A template with every @KEY@ replaced; values never hold '|', '&' or '\'.
render() {
    sed -e "s|@REGION@|$REGION|g" -e "s|@ACCOUNT@|$ACCOUNT|g" \
        -e "s|@BUCKET@|$BUCKET|g" -e "s|@SYS_PATH@|$SYS_PATH|g" \
        -e "s|@CLUSTER_ID@|$NAME|g" -e "s|@WORKGROUP@|$NAME|g" \
        -e "s|@WORKGROUP_ARN@|${WORKGROUP_ARN:-}|g" -e "s|@ADMIN_USER@|$ADMIN_USER|g" \
        -e "s|@DB@|$DB|g" -e "s|@ROLE_ARN@|${ROLE_ARN:-}|g" \
        -e "s|@ACCESS_KEY@|${ACCESS_KEY:-}|g" -e "s|@SECRET_KEY@|${SECRET_KEY:-}|g" \
        -e "s|@PROVISIONED_HOST@|${PROVISIONED_HOST:-}|g" \
        -e "s|@SERVERLESS_HOST@|${SERVERLESS_HOST:-}|g" \
        -e "s|@PROVISIONED_ADMIN_PASSWORD@|${PROVISIONED_ADMIN_PASSWORD:-}|g" \
        -e "s|@SERVERLESS_ADMIN_PASSWORD@|${SERVERLESS_ADMIN_PASSWORD:-}|g" \
        "$here/$1"
}

# 8-64 characters, upper, lower and digit, none of ' " \ / @ or space.
new_password() { printf '%sAa1-' "$(openssl rand -base64 24 | tr -d '/+=\n' | cut -c1-24)"; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# 0. The bucket, region and key of FROM_SYS, from its descriptor.
KEY_USER=""
if [ -n "$FROM_SYS" ]; then
    meta=$(tdd_ system info --sys "$FROM_SYS" --format json |
        jq -c 'select(.event == "ok") | .descriptors[0].meta')
    [ -n "$meta" ] || { echo "cannot read system $FROM_SYS (is the crypto key set?)" >&2; exit 1; }
    BUCKET=$(jq -r '.BUCKET // ""' <<<"$meta")
    REGION=$(jq -r '.REGION // ""' <<<"$meta")
    ACCESS_KEY=$(jq -r '.ACCESS_KEY // ""' <<<"$meta")
    SECRET_KEY=$(jq -r '.SECRET_KEY // ""' <<<"$meta")
    unset meta
    if [ -z "$BUCKET" ] || [ -z "$REGION" ] || [ -z "$ACCESS_KEY" ] || [ -z "$SECRET_KEY" ]; then
        echo "system $FROM_SYS lacks a bucket, region or access key" >&2
        exit 1
    fi
    KEY_USER=$(aws_admin iam get-access-key-last-used --access-key-id "$ACCESS_KEY" \
        --query UserName --output text)
    [ -n "$KEY_USER" ] && [ "$KEY_USER" != None ] ||
        { echo "no IAM user owns $FROM_SYS's key $ACCESS_KEY in this account" >&2; exit 1; }
fi

ACCOUNT=$(aws_admin sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-$NAME-$ACCOUNT-$REGION}  # globally unique
if [ -z "$ALLOW_CIDR" ]; then
    ALLOW_CIDR="$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')/32"
fi
echo "-> account $ACCOUNT, region $REGION, bucket $BUCKET, staging $SYS_PATH/, 5439 open to $ALLOW_CIDR"
[ -z "$KEY_USER" ] || echo "-> $FROM_SYS's key $ACCESS_KEY belongs to IAM user $KEY_USER"

# 1. The staging bucket -- only one of our own: a shared bucket's settings are
#    its owner's (a lifecycle configuration replaces every rule already there).
if [ -z "$FROM_SYS" ]; then
    if ! aws_admin s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
        aws_admin s3api create-bucket --bucket "$BUCKET" \
            --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
    fi
    aws_admin s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
        BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    aws_admin s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration \
        "{\"Rules\": [{\"ID\": \"expire-tdd\", \"Status\": \"Enabled\",
          \"Filter\": {\"Prefix\": \"$SYS_PATH/\"}, \"Expiration\": {\"Days\": 14},
          \"AbortIncompleteMultipartUpload\": {\"DaysAfterInitiation\": 1}}]}"
fi

# 2. The COPY role.
cp "$here/copy-role-trust.json" "$work/trust.json"
render copy-role-policy.json >"$work/copy.json"
if ! aws_admin iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
    aws_admin iam create-role --role-name "$ROLE" \
        --assume-role-policy-document "file://$work/trust.json" \
        --description "tdd redshift: COPY from s3://$BUCKET/$SYS_PATH" >/dev/null
fi
aws_admin iam put-role-policy --role-name "$ROLE" --policy-name staging-read \
    --policy-document "file://$work/copy.json"
ROLE_ARN=$(aws_admin iam get-role --role-name "$ROLE" --query Role.Arn --output text)
echo "-> COPY role $ROLE_ARN"

# 3. The network: the default VPC, its subnets, one security group.
VPC=$(aws_admin ec2 describe-vpcs --filters Name=is-default,Values=true \
    --query 'Vpcs[0].VpcId' --output text)
[ "$VPC" != None ] || { echo "no default VPC in $REGION" >&2; exit 1; }
SUBNETS=$(aws_admin ec2 describe-subnets --filters Name=vpc-id,Values="$VPC" \
    --query 'Subnets[].SubnetId' --output text)
SG=$(aws_admin ec2 describe-security-groups \
    --filters Name=vpc-id,Values="$VPC" Name=group-name,Values="$NAME" \
    --query 'SecurityGroups[0].GroupId' --output text)
if [ "$SG" = None ]; then
    SG=$(aws_admin ec2 create-security-group --group-name "$NAME" --vpc-id "$VPC" \
        --description "tdd redshift: 5439" --query GroupId --output text)
fi
aws_admin ec2 authorize-security-group-ingress --group-id "$SG" \
    --protocol tcp --port 5439 --cidr "$ALLOW_CIDR" >/dev/null 2>&1 || true  # already there
if ! aws_admin redshift describe-cluster-subnet-groups \
    --cluster-subnet-group-name "$NAME" >/dev/null 2>&1; then
    # shellcheck disable=SC2086 # one subnet id per word
    aws_admin redshift create-cluster-subnet-group --cluster-subnet-group-name "$NAME" \
        --description "tdd redshift: the default VPC" --subnet-ids $SUBNETS >/dev/null
fi
echo "-> VPC $VPC, security group $SG"

# 4. The provisioned cluster.
if ! aws_admin redshift describe-clusters --cluster-identifier "$NAME" >/dev/null 2>&1; then
    PROVISIONED_ADMIN_PASSWORD=$(new_password)
    aws_admin redshift create-cluster --cluster-identifier "$NAME" \
        --cluster-type single-node --node-type "$NODE_TYPE" \
        --master-username "$ADMIN_USER" --master-user-password "$PROVISIONED_ADMIN_PASSWORD" \
        --db-name "$DB" --port 5439 --publicly-accessible \
        --cluster-subnet-group-name "$NAME" --vpc-security-group-ids "$SG" \
        --iam-roles "$ROLE_ARN" --default-iam-role-arn "$ROLE_ARN" >/dev/null
    echo "-> creating cluster $NAME ($NODE_TYPE, single node)"
else
    echo "-> cluster $NAME exists: its admin password is the one in the first item"
fi

# 5. The serverless namespace and workgroup.
if ! aws_admin redshift-serverless get-namespace --namespace-name "$NAME" >/dev/null 2>&1; then
    SERVERLESS_ADMIN_PASSWORD=$(new_password)
    aws_admin redshift-serverless create-namespace --namespace-name "$NAME" \
        --admin-username "$ADMIN_USER" --admin-user-password "$SERVERLESS_ADMIN_PASSWORD" \
        --db-name "$DB" --iam-roles "$ROLE_ARN" --default-iam-role-arn "$ROLE_ARN" >/dev/null
    echo "-> created namespace $NAME"
else
    echo "-> namespace $NAME exists: its admin password is the one in the first item"
fi
if ! aws_admin redshift-serverless get-workgroup --workgroup-name "$NAME" >/dev/null 2>&1; then
    # shellcheck disable=SC2086 # one subnet id per word
    aws_admin redshift-serverless create-workgroup --workgroup-name "$NAME" \
        --namespace-name "$NAME" --base-capacity "$BASE_RPU" --port 5439 \
        --publicly-accessible --subnet-ids $SUBNETS --security-group-ids "$SG" >/dev/null
    echo "-> creating workgroup $NAME ($BASE_RPU RPU)"
fi
WORKGROUP_ARN=$(aws_admin redshift-serverless get-workgroup --workgroup-name "$NAME" \
    --query workgroup.workgroupArn --output text)

# 6. The IAM user, its policy and an access key.
POLICY_ARN=arn:aws:iam::$ACCOUNT:policy/$NAME
render access-key-policy.json >"$work/access.json"
if aws_admin iam get-policy --policy-arn "$POLICY_ARN" >/dev/null 2>&1; then
    # Keep at most five versions: drop the oldest non-default one before adding another.
    OLD=$(aws_admin iam list-policy-versions --policy-arn "$POLICY_ARN" \
        --query 'Versions[?!IsDefaultVersion].VersionId' --output text | awk '{print $NF}')
    if [ -n "$OLD" ] && [ "$OLD" != None ]; then
        aws_admin iam delete-policy-version --policy-arn "$POLICY_ARN" --version-id "$OLD"
    fi
    aws_admin iam create-policy-version --policy-arn "$POLICY_ARN" \
        --policy-document "file://$work/access.json" --set-as-default >/dev/null
else
    aws_admin iam create-policy --policy-name "$NAME" \
        --policy-document "file://$work/access.json" \
        --description "tdd redshift: credentials for cluster and workgroup $NAME, staging s3://$BUCKET/$SYS_PATH" \
        >/dev/null
fi
if [ -n "$KEY_USER" ]; then
    # FROM_SYS's key, as it is: the policy goes to the user who owns it.
    aws_admin iam attach-user-policy --user-name "$KEY_USER" --policy-arn "$POLICY_ARN"
    echo "-> policy $NAME attached to $KEY_USER, access key $ACCESS_KEY (database user IAM:$KEY_USER on serverless)"
else
    KEY_USER=$NAME
    aws_admin iam get-user --user-name "$KEY_USER" >/dev/null 2>&1 ||
        aws_admin iam create-user --user-name "$KEY_USER" >/dev/null
    aws_admin iam attach-user-policy --user-name "$KEY_USER" --policy-arn "$POLICY_ARN"
    KEYS=$(aws_admin iam create-access-key --user-name "$KEY_USER" \
        --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text)
    read -r ACCESS_KEY SECRET_KEY <<<"$KEYS"
    echo "-> user $KEY_USER, new access key $ACCESS_KEY (database user IAM:$KEY_USER on serverless)"
fi

# Wait for both endpoints: a cluster takes minutes, a workgroup a few more.
echo "-> waiting for cluster $NAME"
aws_admin redshift wait cluster-available --cluster-identifier "$NAME"
PROVISIONED_HOST=$(aws_admin redshift describe-clusters --cluster-identifier "$NAME" \
    --query 'Clusters[0].Endpoint.Address' --output text)
echo "-> waiting for workgroup $NAME"
for _ in $(seq 1 90); do
    STATUS=$(aws_admin redshift-serverless get-workgroup --workgroup-name "$NAME" \
        --query workgroup.status --output text)
    [ "$STATUS" = AVAILABLE ] && break
    sleep 20
done
[ "$STATUS" = AVAILABLE ] || { echo "workgroup $NAME is $STATUS after 30 minutes" >&2; exit 1; }
SERVERLESS_HOST=$(aws_admin redshift-serverless get-workgroup --workgroup-name "$NAME" \
    --query workgroup.endpoint.address --output text)
echo "-> provisioned $PROVISIONED_HOST, serverless $SERVERLESS_HOST"

# 7. The 1Password items (tdd system 1p-template --type ..., filled in). An item
#    of a cluster or namespace that existed has no admin password: fill it in.
umask 077
for type in provisioned serverless; do
    render "redshift$type-1p.template.json" >"$OUT/redshift$type-1p.json"
done
echo "-> wrote $OUT/redshiftprovisioned-1p.json and $OUT/redshiftserverless-1p.json"
echo "   (they hold the admin passwords and the secret key: file them, then delete them)"
