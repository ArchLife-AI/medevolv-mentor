#!/usr/bin/env bash
set -euo pipefail

if [ "${GITHUB_REF:-}" != "refs/heads/main" ]; then
  printf 'Error: publishing is allowed only for refs/heads/main.\n' >&2
  exit 1
fi

if [ "${GITHUB_EVENT_NAME:-}" != "push" ]; then
  printf 'Error: publishing is allowed only for push events.\n' >&2
  exit 1
fi

if [ -z "${GITHUB_TOKEN:-}" ]; then
  printf 'Error: GITHUB_TOKEN is required.\n' >&2
  exit 1
fi

if [ -z "${GITHUB_REPOSITORY:-}" ]; then
  printf 'Error: GITHUB_REPOSITORY is required.\n' >&2
  exit 1
fi

unset PUSH_TOKEN
PUSH_TOKEN="$GITHUB_TOKEN"
unset GITHUB_TOKEN

REPORT_PATH="${1:-eval_report.json}"
if [ ! -f "$REPORT_PATH" ]; then
  printf 'Error: report file not found: %s\n' "$REPORT_PATH" >&2
  exit 1
fi

if ! printf '%s\n' "$GITHUB_REPOSITORY" |
  grep -Eq '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$'; then
  printf 'Error: GITHUB_REPOSITORY must be owner/name.\n' >&2
  exit 1
fi

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
TEMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/eval-report.XXXXXX")"
WORKTREE="$TEMP_ROOT/worktree"
ASKPASS="$TEMP_ROOT/askpass.sh"

cleanup() {
  if [ -d "$WORKTREE" ]; then
    git -C "$REPO_ROOT" worktree remove --force "$WORKTREE" >/dev/null 2>&1 || true
  fi
  rm -f "$ASKPASS"
  rmdir "$TEMP_ROOT" 2>/dev/null || true
}
trap cleanup EXIT HUP INT TERM

cat > "$ASKPASS" <<'EOF'
#!/bin/sh
case "$1" in
  *Username*) printf '%s\n' 'x-access-token' ;;
  *) printf '%s\n' "$GITHUB_TOKEN" ;;
esac
EOF
chmod 700 "$ASKPASS"

unset GIT_ASKPASS
export GIT_TERMINAL_PROMPT=0
REMOTE_URL="https://github.com/${GITHUB_REPOSITORY}.git"
SOURCE_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"

git -C "$REPO_ROOT" worktree add --detach "$WORKTREE" HEAD >/dev/null
if git -C "$REPO_ROOT" -c credential.helper= ls-remote --exit-code \
  "$REMOTE_URL" refs/heads/eval-reports >/dev/null 2>&1; then
  git -C "$WORKTREE" -c credential.helper= fetch "$REMOTE_URL" \
    +refs/heads/eval-reports:refs/remotes/publish/eval-reports
  git -C "$WORKTREE" checkout -B eval-reports refs/remotes/publish/eval-reports
  if [ "$(git -C "$WORKTREE" rev-parse --is-shallow-repository)" = "true" ]; then
    git -C "$WORKTREE" -c credential.helper= fetch --unshallow \
      "$REMOTE_URL" refs/heads/main
  fi
  EXISTING_FILES="$(git -C "$WORKTREE" ls-tree -r --name-only refs/remotes/publish/eval-reports)"
  if [ "$EXISTING_FILES" != "eval_report.json" ]; then
    printf 'Error: existing eval-reports branch must contain only eval_report.json.\n' >&2
    exit 1
  fi
  if git -C "$WORKTREE" merge-base "$SOURCE_SHA" \
    refs/remotes/publish/eval-reports >/dev/null 2>&1; then
    printf 'Error: existing eval-reports branch is not orphaned from main.\n' >&2
    exit 1
  else
    MERGE_BASE_STATUS=$?
    if [ "$MERGE_BASE_STATUS" -ne 1 ]; then
      printf 'Error: could not verify eval-reports branch ancestry.\n' >&2
      exit 1
    fi
  fi
else
  git -C "$WORKTREE" checkout --orphan eval-reports
  git -C "$WORKTREE" rm -rf --ignore-unmatch . >/dev/null
fi

rm -f "$WORKTREE/eval_report.json"
cp "$REPORT_PATH" "$WORKTREE/eval_report.json"
git -C "$WORKTREE" add -- eval_report.json
if git -C "$WORKTREE" diff --cached --quiet -- eval_report.json; then
  printf 'Evaluation report is unchanged; nothing to publish.\n'
  exit 0
fi
git -C "$WORKTREE" -c user.name="github-actions[bot]" \
  -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit -m "Publish evaluation report"
GITHUB_TOKEN="$PUSH_TOKEN" GIT_ASKPASS="$ASKPASS" \
  git -C "$WORKTREE" -c credential.helper= push \
    "$REMOTE_URL" HEAD:refs/heads/eval-reports
