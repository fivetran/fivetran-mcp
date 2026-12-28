#!/bin/bash
# Download the latest OpenAPI spec, regenerate the definitions, and bump the
# version if anything changed.
#
#   bash sync_openapi.sh          update the local files only
#   bash sync_openapi.sh --push   also commit and push

# Stop at the first error, so a failed step never gets committed.
set -euo pipefail

# Run from the repo folder, wherever the script is called from.
cd "$(dirname "$0")"

# Only accept --push or nothing, so a typo doesn't look like a local run.
if [ $# -gt 1 ] || [ "${1:---push}" != "--push" ]; then
  echo "Usage: bash sync_openapi.sh [--push]"
  exit 1
fi

# The spec file in the main folder that gets replaced.
SPEC=fivetran-open-api-definition.json

# Reset the generated files to the last commit, so changes are always compared
# against it. This lets you run locally first, then again with --push.
git checkout HEAD -- "$SPEC" open-api-definitions
git clean -fdq open-api-definitions

# Download the latest spec over the existing one.
curl -fsSL https://fivetran.com/assets-docs/openapi/file_v1.json -o "$SPEC"

# Regenerate open-api-definitions/ from the new spec.
output=$(python3 split_openapi_by_endpoint.py "$SPEC" open-api-definitions)

# Keep only the summary of what changed, and show it.
changes=$(echo "$output" | sed -n '/^Changes vs/,$p')
echo "$changes"

# Nothing changed: put the files back as they were and stop.
if [ "$changes" = "Changes vs. previous run: none" ]; then
  git checkout HEAD -- "$SPEC" open-api-definitions
  exit 0
fi

# Read the version from the last commit, so running twice only bumps it once.
old=$(git show HEAD:pyproject.toml | sed -n 's/^version = "\(.*\)"/\1/p')
IFS=. read -r major minor patch <<< "$old"

# Tools or endpoints added/removed: 0.6.1 -> 0.7.0. Anything else: 0.6.1 -> 0.6.2.
# Configs have a "/" in their name, so new connectors don't count as added here.
if grep -qE '^    [+-] [^/]+$' <<< "$changes"; then
  version="$major.$((minor + 1)).0"
else
  version="$major.$minor.$((patch + 1))"
fi

# Write the new version to pyproject.toml and uv.lock. In both files it's on the
# line right after the package name.
perl -0pi -e 's/(name = "fivetran-mcp"\nversion = )"[^"]+"/$1"'"$version"'"/' pyproject.toml uv.lock
echo "Version: $old -> $version"

# With --push, commit everything with the list of changes as the message, then push.
if [ "${1:-}" = "--push" ]; then
  git add "$SPEC" open-api-definitions pyproject.toml uv.lock
  git commit -m "Update OpenAPI definitions, bump to $version" -m "$changes"
  git push
fi