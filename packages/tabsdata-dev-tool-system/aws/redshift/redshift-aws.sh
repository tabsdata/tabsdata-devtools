#
# Copyright 2026 Tabsdata Inc.
#

# Sourced by redshift-setup.sh and redshift-teardown.sh: how they reach AWS, as
# the administrator a tdd admin system (ADMIN_SYS) holds, in REGION.
#
# MFA. An account whose policy denies what was not signed with MFA lets a plain
# access key through (the request carries no MFA flag at all) but not what AWS
# services do on its behalf: Redshift's own EC2 calls carry the flag as false and
# are denied, so creating a cluster or a workgroup fails. start_session asks for
# the admin's MFA code and gets a session with sts get-session-token, which every
# later call uses. `tdd admin aws` drops session tokens, so a call in a session
# runs `aws` itself, as tdd admin does: the user's profiles, config and
# credentials files left out.
#
#   MFA=auto   ask when the admin user has an MFA device (the default)
#   MFA=on     the same, and fail when it has none
#   MFA=off    never ask: every call through `tdd admin aws`
#   MFA_SERIAL the device (default: the admin user's first)
#   MFA_CODE   the code, for a run with no terminal to ask on
#   MFA_SECONDS how long the session lasts (default 14400: 4 hours)

# The tdd function of a tdd dir installed before it was made safe under `set -e`
# ends such a script when no default option applies (tdd-source.sh is
# generated, so only a reinstall brings the fix), so it runs in a subshell
# without it; its own status still stops the script.
tdd_() { (set +e; tdd "$@"); }

_session_id="" _session_secret="" _session_token=""

aws_admin() {
    if [ -z "$_session_token" ]; then
        tdd_ admin aws --sys "$ADMIN_SYS" --region "$REGION" --no-cli-pager "$@"
        return
    fi
    env -u AWS_PROFILE -u AWS_DEFAULT_PROFILE -u AWS_ROLE_ARN -u AWS_ROLE_SESSION_NAME \
        -u AWS_WEB_IDENTITY_TOKEN_FILE -u AWS_CONTAINER_CREDENTIALS_RELATIVE_URI \
        -u AWS_CONTAINER_CREDENTIALS_FULL_URI -u AWS_CONTAINER_AUTHORIZATION_TOKEN \
        AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \
        AWS_ACCESS_KEY_ID="$_session_id" AWS_SECRET_ACCESS_KEY="$_session_secret" \
        AWS_SESSION_TOKEN="$_session_token" \
        aws --region "$REGION" --no-cli-pager "$@"
}

start_session() {
    local mode=${MFA:-auto} serial code creds seconds=${MFA_SECONDS:-14400}
    [ "$mode" != off ] || return 0
    serial=${MFA_SERIAL:-}
    if [ -z "$serial" ]; then
        serial=$(aws_admin iam list-mfa-devices --query 'MFADevices[0].SerialNumber' --output text)
    fi
    if [ -z "$serial" ] || [ "$serial" = None ]; then
        if [ "$mode" = on ]; then
            echo "the user of admin system $ADMIN_SYS has no MFA device (set MFA_SERIAL?)" >&2
            return 1
        fi
        echo "-> the user of admin system $ADMIN_SYS has no MFA device: no MFA session" >&2
        return 0
    fi
    code=${MFA_CODE:-}
    if [ -z "$code" ]; then
        if ! { : >/dev/tty; } 2>/dev/null; then
            echo "no terminal to ask the MFA code on: set MFA_CODE (or MFA=off)" >&2
            return 1
        fi
        printf 'MFA code for %s: ' "$serial" >/dev/tty
        read -r code </dev/tty
    fi
    creds=$(aws_admin sts get-session-token --serial-number "$serial" --token-code "$code" \
        --duration-seconds "$seconds" \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' --output text) || return 1
    read -r _session_id _session_secret _session_token <<<"$creds"
    echo "-> MFA session for $serial, $((seconds / 60)) minutes"
}
