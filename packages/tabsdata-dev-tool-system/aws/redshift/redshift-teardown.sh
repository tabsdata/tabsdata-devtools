#!/usr/bin/env bash
#
# Copyright 2026 Tabsdata Inc.
#

# Removes everything redshift-setup.sh created, with the same variables: the
# workgroup and namespace, the cluster (no final snapshot), the subnet and
# security groups, the policy (detached from every user holding it), the COPY
# role, and the staging. With FROM_SYS (default s3) the bucket, the key and its
# user are that system's: only SYS_PATH/ is emptied. Without (FROM_SYS=''), the
# IAM user with its keys and the bucket go too. Purge and destroy the tdd
# systems first:
#
#   tdd system purge --sys redshiftprovisioned,redshiftserverless --external-prefix '' --force
#   tdd system destroy --sys redshiftprovisioned,redshiftserverless
#   REGION=eu-west-1 ./redshift-teardown.sh

set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck disable=SC1091
. "${TDD_DIR:-$HOME/.tdd}/tdd-source.sh"
set -u

FROM_SYS=${FROM_SYS-s3}
REGION=${REGION:-eu-west-1}
ADMIN_SYS=${ADMIN_SYS:-adminaws}
NAME=${NAME:-tabsdata-dev-redshift}
ROLE=${ROLE:-$NAME-copy}
SYS_PATH=${SYS_PATH:-redshift}

. "$here/redshift-aws.sh"
start_session

if [ -n "$FROM_SYS" ]; then
    meta=$(tdd_ system info --sys "$FROM_SYS" --format json |
        jq -c 'select(.event == "ok") | .descriptors[0].meta | {BUCKET, REGION}')
    [ -n "$meta" ] || { echo "cannot read system $FROM_SYS (is the crypto key set?)" >&2; exit 1; }
    BUCKET=$(jq -r '.BUCKET' <<<"$meta")
    REGION=$(jq -r '.REGION' <<<"$meta")
fi

ACCOUNT=$(aws_admin sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-$NAME-$ACCOUNT-$REGION}

if aws_admin redshift-serverless get-workgroup --workgroup-name "$NAME" >/dev/null 2>&1; then
    aws_admin redshift-serverless delete-workgroup --workgroup-name "$NAME" >/dev/null
    echo "-> deleting workgroup $NAME"
    while aws_admin redshift-serverless get-workgroup --workgroup-name "$NAME" >/dev/null 2>&1; do
        sleep 20
    done
fi
if aws_admin redshift-serverless get-namespace --namespace-name "$NAME" >/dev/null 2>&1; then
    aws_admin redshift-serverless delete-namespace --namespace-name "$NAME" >/dev/null
    echo "-> deleting namespace $NAME"
fi
if aws_admin redshift describe-clusters --cluster-identifier "$NAME" >/dev/null 2>&1; then
    aws_admin redshift delete-cluster --cluster-identifier "$NAME" \
        --skip-final-cluster-snapshot >/dev/null
    echo "-> deleting cluster $NAME"
    aws_admin redshift wait cluster-deleted --cluster-identifier "$NAME"
fi
aws_admin redshift delete-cluster-subnet-group --cluster-subnet-group-name "$NAME" 2>/dev/null || true
while aws_admin redshift-serverless get-namespace --namespace-name "$NAME" >/dev/null 2>&1; do
    sleep 20
done
SG=$(aws_admin ec2 describe-security-groups --filters Name=group-name,Values="$NAME" \
    --query 'SecurityGroups[0].GroupId' --output text)
# The endpoints' network interfaces go a little after their owner.
if [ "$SG" != None ]; then
    for _ in $(seq 1 30); do
        aws_admin ec2 delete-security-group --group-id "$SG" 2>/dev/null && break
        sleep 20
    done
fi

POLICY_ARN=arn:aws:iam::$ACCOUNT:policy/$NAME
if aws_admin iam get-policy --policy-arn "$POLICY_ARN" >/dev/null 2>&1; then
    for u in $(aws_admin iam list-entities-for-policy --policy-arn "$POLICY_ARN" \
        --query 'PolicyUsers[].UserName' --output text); do
        aws_admin iam detach-user-policy --user-name "$u" --policy-arn "$POLICY_ARN"
        echo "-> policy $NAME detached from $u"
    done
    for v in $(aws_admin iam list-policy-versions --policy-arn "$POLICY_ARN" \
        --query 'Versions[?!IsDefaultVersion].VersionId' --output text); do
        aws_admin iam delete-policy-version --policy-arn "$POLICY_ARN" --version-id "$v"
    done
    aws_admin iam delete-policy --policy-arn "$POLICY_ARN"
fi
# A user of our own exists only when the setup ran without FROM_SYS.
if [ -z "$FROM_SYS" ] && aws_admin iam get-user --user-name "$NAME" >/dev/null 2>&1; then
    for k in $(aws_admin iam list-access-keys --user-name "$NAME" \
        --query 'AccessKeyMetadata[].AccessKeyId' --output text); do
        aws_admin iam delete-access-key --user-name "$NAME" --access-key-id "$k"
    done
    aws_admin iam delete-user --user-name "$NAME"
fi
if aws_admin iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
    aws_admin iam delete-role-policy --role-name "$ROLE" --policy-name staging-read 2>/dev/null || true
    aws_admin iam delete-role --role-name "$ROLE"
fi
if [ -n "$FROM_SYS" ]; then
    aws_admin s3 rm "s3://$BUCKET/$SYS_PATH/" --recursive >/dev/null
    echo "-> emptied s3://$BUCKET/$SYS_PATH/ ($FROM_SYS's bucket, key and user kept)"
elif aws_admin s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
    aws_admin s3 rb "s3://$BUCKET" --force >/dev/null
    echo "-> removed bucket $BUCKET"
fi
echo "-> removed cluster, workgroup, namespace, network, policy and COPY role"
