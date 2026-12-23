#!/usr/bin/env bash
set -euo pipefail

git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"

echo "Ref: $GITHUB_REF"
echo "SHA: $GITHUB_SHA"

VERSION="${GITHUB_REF#refs/tags/}"
echo "Current version tag: ${VERSION}"

echo "Collecting all version tags..."
STABLE_BEFORE="$(git ls-remote origin refs/tags/stable | cut -f1)"
git fetch --force --tags origin
ALL_V_TAGS="$(git tag --list 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' || true)"

if [[ -z "${ALL_V_TAGS}" ]]; then
  echo "No version tags found. Skipping stable update."
  exit 0
fi

echo "All version tags:"
echo "${ALL_V_TAGS}"

LATEST_TAG="$(printf '%s\n' "${ALL_V_TAGS}" | sort -V | tail -n1)"

echo "Highest version tag: ${LATEST_TAG}"

if [[ "${VERSION}" != "${LATEST_TAG}" ]]; then
  echo "Current version ${VERSION} is NOT the highest version."
  echo "Stable tag will NOT be updated."
  exit 0
fi

echo "Current version ${VERSION} IS the highest version."
echo "Updating 'stable' tag..."

if ! git push --force-with-lease="refs/tags/stable:${STABLE_BEFORE}" origin "${GITHUB_SHA}:refs/tags/stable"; then
  if [[ "$(git ls-remote origin refs/tags/stable | cut -f1)" == "${STABLE_BEFORE}" ]]; then
    exit 1
  fi
  echo "Another release moved 'stable' meanwhile. Checking again..."
  exec bash "$0"
fi

echo "Stable tag updated to ${VERSION}."
