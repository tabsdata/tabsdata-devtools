#!/bin/sh
#
# Copyright 2026 Tabsdata Inc.
#
# Stands in for aws, az and gcloud (installed under each name): records its
# argv and the environment it got in $FAKE_DIR/<name>.calls and .env, answers
# the calls `tdd admin --status` makes, and for `sleep` records its scratch
# folder and waits, to be stopped.

name=$(basename "$0")
printf '%s\n' "$*" >> "$FAKE_DIR/$name.calls"
env | sort > "$FAKE_DIR/$name.env"
case "$name $1 $2" in
    "gcloud "*)
        key="${CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE:-}"
        [ -n "$key" ] && cat "$key" > "$FAKE_DIR/gcloud.key" ;;
esac
case "$name $1 $2" in
    "aws sts get-caller-identity")
        printf '{"Account": "%s", "Arn": "%s"}\n' "$FAKE_ACCOUNT" "$FAKE_ARN" ;;
    "az login "*) exit "${FAKE_LOGIN_STATUS:-0}" ;;
    "az account show")
        printf '{"tenantId": "t-1", "user": {"name": "c-1", "type": "servicePrincipal"}}\n' ;;
    "gcloud organizations describe")
        printf '{"name": "organizations/%s", "displayName": "Acme"}\n' "$3" ;;
    "gcloud projects describe") printf '{"projectId": "%s"}\n' "$3" ;;
    *" fail "*) exit 3 ;;
    *" sleep "*)
        printf '%s\n' "${AZURE_CONFIG_DIR:-${CLOUDSDK_CONFIG:-}}" > "$FAKE_DIR/$name.scratch"
        sleep 30 ;;
esac
exit 0
