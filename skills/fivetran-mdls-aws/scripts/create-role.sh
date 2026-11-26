#!/usr/bin/env bash
# Create the Fivetran MDLS IAM role (trust policy + one merged permission policy).
#
# Usage:
#   ./create-role.sh <EXTERNAL_ID> <BUCKET> <PREFIX> <REGION> <ACCOUNT_ID> [ROLE_NAME]
#
# EXTERNAL_ID is the Fivetran *group id* — see SKILL.md step 3.
set -euo pipefail

EXTERNAL_ID="${1:?external id (Fivetran group id)}"
BUCKET="${2:?bucket name}"
PREFIX="${3:?prefix path, e.g. fivetran}"
REGION="${4:?aws region, e.g. us-east-1}"
ACCOUNT_ID="${5:?aws account id}"
ROLE_NAME="${6:-FivetranManagedDataLakeRole}"

ASSETS="$(cd "$(dirname "$0")/../assets" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

subst() {
  sed -e "s|{EXTERNAL_ID}|$EXTERNAL_ID|g" \
      -e "s|{BUCKET}|$BUCKET|g" \
      -e "s|{PREFIX}|$PREFIX|g" \
      -e "s|{REGION}|$REGION|g" \
      -e "s|{ACCOUNT_ID}|$ACCOUNT_ID|g" "$1"
}
subst "$ASSETS/trust-policy.json"      > "$TMP/trust.json"
subst "$ASSETS/permission-policy.json" > "$TMP/perm.json"

python3 -c "import json,sys; json.load(open('$TMP/trust.json')); json.load(open('$TMP/perm.json'))"

aws iam create-role --role-name "$ROLE_NAME" \
  --assume-role-policy-document "file://$TMP/trust.json" \
  --description "Fivetran Managed Data Lake Service -> s3://$BUCKET/$PREFIX + Glue Catalog" \
  --query 'Role.Arn' --output text

aws iam put-role-policy --role-name "$ROLE_NAME" \
  --policy-name FivetranMdlsAccess \
  --policy-document "file://$TMP/perm.json"

echo
echo "Role ARN:    arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}"
echo "External ID: ${EXTERNAL_ID}"
echo "Pass the role ARN to create_destination — it cannot be patched in later."
