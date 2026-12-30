#!/usr/bin/env bash
# Lint, type and test checks, for local runs and for .github/workflows/quality.yml.
#
# Every check runs even if an earlier one fails, and a summary comes last.
#   gate    the current code passes; a failure fails the run
#   report  the current code has findings; they are listed but do not fail the run
#           (a tool that crashes always does)
# To enforce a check once its findings are fixed, change its "report" to "gate" below.
# Settings for the tools are in pyproject.toml and .markdownlint.jsonc.
#
# Pylint is not here because it has its own workflow, pylint.yml.
set -uo pipefail

usage() {
    cat <<'EOF'
Usage: bash scripts/run_quality_checks.sh [--fast] [--strict]

  --fast    skip the slow checks: Skylos, the dependency audit and the tests
  --strict  fail on the findings of "report" checks too

Setup: pip install -e ".[lint]" and npm install --global markdownlint-cli2
Python: $QUALITY_PYTHON, else the active virtualenv or conda environment, else
.venv, else python3.
EOF
}

fast=0
strict=0
for arg in "$@"; do
    case "$arg" in
        --fast) fast=1 ;;
        --strict) strict=1 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

# Git sets GIT_DIR in hooks, which would mislead tools that call git themselves.
unset GIT_DIR
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 2

find_python() {
    local candidate
    for candidate in \
        "${QUALITY_PYTHON:-}" \
        "${VIRTUAL_ENV:+$VIRTUAL_ENV/bin/python}" \
        "${CONDA_PREFIX:+$CONDA_PREFIX/bin/python}" \
        "$PWD/.venv/bin/python"
    do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    command -v python3
}

if ! python="$(find_python)"; then
    echo "❌ No Python found." >&2
    exit 2
fi
# Use the tools installed beside that Python before any others on the PATH.
PATH="$(dirname "$python"):$PATH"
export PATH

missing=()
tools=(ruff mypy ty pyrefly vulture shellcheck)
if [ "$fast" -eq 0 ]; then
    tools+=(skylos pip-audit pytest)
fi
for tool in "${tools[@]}"; do
    command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
"$python" -c "import yaml" 2>/dev/null || missing+=(PyYAML)
if [ "${#missing[@]}" -gt 0 ]; then
    echo "❌ Not installed for $python: ${missing[*]}" >&2
    usage >&2
    exit 2
fi

log="$(mktemp "${TMPDIR:-/tmp}/shinestacker-quality.XXXXXX")"
trap 'rm -f "$log"' EXIT
summary=""
failed=0

# check gate|report NAME COMMAND...
check() {
    local level="$1" name="$2" status=0 icon count
    shift 2
    if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::group::$name"; else echo "=== $name ==="; fi
    "$@" </dev/null 2>&1 | tee "$log"
    status="${PIPESTATUS[0]}"
    if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::endgroup::"; else echo; fi

    # The totals that the tool prints, such as "Found 12 errors".
    count="$(grep -Eo '(Found|Summary:) [0-9]+ (known )?[a-z]+|[0-9]+ (security|quality|AI-defect) issues?|[0-9]+ files? would be reformatted|[0-9]+ (failed|passed)' "$log" \
        | sed -E 's/^(Found|Summary:) //' | sort -u | paste -sd , - | sed 's/,/, /g')"
    if [ "$status" -eq 0 ]; then
        icon="✅"
    elif [ "$status" -eq 1 ] && [ "$level" = report ] && [ "$strict" -eq 0 ]; then
        icon="⚠️ "
    else
        icon="❌"
        failed=1
    fi
    [ "$status" -gt 1 ] && count="could not finish (exit $status)"
    summary="$summary$icon $name${count:+: $count}"$'\n'
}

check_syntax() {
    "$python" - .github/workflows/*.yml .readthedocs.yaml pyproject.toml <<'PY'
import sys
import tomllib
from pathlib import Path

import yaml

failed = False
for name in sys.argv[1:]:
    text = Path(name).read_text(encoding="utf-8")
    try:
        tomllib.loads(text) if name.endswith(".toml") else list(yaml.safe_load_all(text))
    except (tomllib.TOMLDecodeError, yaml.YAMLError) as err:
        print(f"{name}: {err}")
        failed = True
sys.exit(failed)
PY
}

# requirements.txt repeats the dependencies in pyproject.toml.
check_requirements() {
    "$python" - <<'PY'
import sys
import tomllib
from pathlib import Path

project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
declared = {item.replace(" ", "") for item in project["dependencies"]}
lines = Path("requirements.txt").read_text(encoding="utf-8").splitlines()
listed = {line.split("#")[0].replace(" ", "") for line in lines} - {""}
for item in sorted(declared - listed):
    print(f"only in pyproject.toml: {item}")
for item in sorted(listed - declared):
    print(f"only in requirements.txt: {item}")
sys.exit(declared != listed)
PY
}

# Vulture exits with 3 when it finds dead code, and with 1 or 2 when it cannot run.
run_vulture() {
    local status=0
    vulture || status=$?
    case "$status" in
        0) return 0 ;;
        3) return 1 ;;
        *) return 2 ;;
    esac
}

run_skylos() {
    # "--format concise" keeps --gate from asking questions on a terminal.
    SKYLOS_NO_CLIPBOARD=1 SKYLOS_GREP_BUDGET=300 NO_COLOR=1 TERM=dumb \
        skylos . --quality --secrets --ai-defects --danger --gate --no-upload --format concise
}

check gate "Workflow and TOML syntax" check_syntax
check report "requirements.txt matches pyproject.toml" check_requirements
check gate "Ruff errors" ruff check --select E9,F63,F7,F82 .
check report "Ruff format" ruff format --check .
check report "Ruff lint" ruff check --output-format concise .
check report "mypy" mypy --python-executable "$python"
check report "ty" ty check --python "$python" --output-format concise --error-on-warning
check gate "Pyrefly" pyrefly check --python-interpreter-path "$python" --min-severity warn
check gate "Vulture dead code" run_vulture
check gate "ShellCheck" shellcheck scripts/*.sh
if command -v markdownlint-cli2 >/dev/null 2>&1; then
    check report "Markdown lint" markdownlint-cli2 "**/*.md" "!**/node_modules/**" "!.venv/**"
else
    echo "Skipping Markdown lint: markdownlint-cli2 is not installed."
fi
if [ "$fast" -eq 0 ]; then
    # Skylos stops if files change while it scans, so it must not overlap the tests.
    check report "Skylos" run_skylos
    # Skylos can also check dependencies, but not version ranges like the ones used here.
    check report "Dependency audit" pip-audit --progress-spinner off -r requirements.txt
    # One process: the tests share output folders. "offscreen" lets the GUI tests run
    # without a display.
    check gate "Tests" env QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" \
        "$python" -m pytest -q --disable-warnings tests
fi

echo "=== Summary ==="
printf '%s' "$summary"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    printf '%s' "$summary" | sed 's/^/- /' >>"$GITHUB_STEP_SUMMARY"
fi
if [ "$failed" -ne 0 ]; then
    echo "❌ Quality checks failed."
    exit 1
fi
echo "✅ No blocking failures. ⚠️  marks findings that are reported only."
