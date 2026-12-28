#!/bin/bash
# Download the latest OpenAPI spec, regenerate the definitions, commit and push.
set -euo pipefail
cd "$(dirname "$0")"

SPEC=fivetran-open-api-definition.json

curl -fsSL https://fivetran.com/assets-docs/openapi/file_v1.json -o "$SPEC"
output=$(python3 split_openapi_by_endpoint.py "$SPEC" open-api-definitions)
changes=$(echo "$output" | sed -n '/^Changes vs/,$p')
echo "$changes"

if [ "$changes" = "Changes vs. previous run: none" ]; then
  git checkout -- "$SPEC"
  exit 0
fi

git add "$SPEC" open-api-definitions
git commit -m "Update OpenAPI definitions" -m "$changes"
git push