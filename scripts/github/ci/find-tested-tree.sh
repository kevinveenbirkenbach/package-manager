#!/usr/bin/env bash
# Param GITHUB_OUTPUT: gets tree=<sha> if the newest own run with these files, of a pull request or by hand, was green
set -euo pipefail

tree="$(git rev-parse 'HEAD^{tree}')"
actions="repos/${GITHUB_REPOSITORY}/actions"
newest='[.artifacts[] | select(.expired | not) | .workflow_run
  | select(.head_repository_id == .repository_id)] | max_by(.id) | .id // empty'
proof='select(.path == ".github/workflows/ci.yml")
  | select(.event == "pull_request" or .event == "workflow_dispatch") | .conclusion'

run="$(gh api "${actions}/artifacts?name=tested-${tree}" --jq "${newest}")" || run=""
result=""
if [[ -n "${run}" ]]; then
  result="$(gh api "${actions}/runs/${run}" --jq "${proof}")" || result=""
fi

if [[ "${result}" == success ]]; then
  echo "tree=${tree}" >> "$GITHUB_OUTPUT"
  echo "Tree ${tree} passed all tests in run ${run} already."
else
  echo "No green run had tree ${tree}, so all tests run."
fi
