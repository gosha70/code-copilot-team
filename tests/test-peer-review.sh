#!/usr/bin/env bash

# test-peer-review.sh — Unit tests for peer-review-runner.sh
#
# Tests TOML parsing, typed provider dispatch, fallback chain,
# and healthcheck failure handling.
#
# Run from the repo root:
#   bash tests/test-peer-review.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUNNER="$SCRIPT_DIR/../scripts/peer-review-runner.sh"
COUNTS_FILE="$SCRIPT_DIR/test-counts.env"
# shellcheck source=/dev/null
source "$COUNTS_FILE"
PASS=0
FAIL=0

assert_exit() {
    local name="$1" expected="$2" actual="$3"
    if [[ "$actual" -eq "$expected" ]]; then
        echo "  PASS: $name (exit $actual)"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: $name (expected exit $expected, got $actual)"
        FAIL=$((FAIL + 1))
    fi
}

assert_contains() {
    local name="$1" haystack="$2" needle="$3"
    if echo "$haystack" | grep -q "$needle"; then
        echo "  PASS: $name"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: $name (expected to contain '$needle')"
        FAIL=$((FAIL + 1))
    fi
}

assert_not_contains() {
    local name="$1" haystack="$2" needle="$3"
    if echo "$haystack" | grep -q "$needle"; then
        echo "  FAIL: $name (should not contain '$needle')"
        FAIL=$((FAIL + 1))
    else
        echo "  PASS: $name"
        PASS=$((PASS + 1))
    fi
}

# ── Test setup ───────────────────────────────────────────────

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# Create a mock project with marker and spec artifacts
setup_project() {
    local project_dir="$TMP/project-$$-$RANDOM"
    mkdir -p "$project_dir/.cct/review"
    mkdir -p "$project_dir/specs/test-feature"
    echo "# Test Plan" > "$project_dir/specs/test-feature/plan.md"

    cat > "$project_dir/.cct/review/pending.json" << 'MARKER'
{
    "feature_id": "test-feature",
    "phase": "build",
    "phase_num": 1,
    "target_ref": "main",
    "subject_provider": "claude",
    "subject_model": "mock-builder-model",
    "subject_model_status": "reported",
    "peer_provider": "",
    "review_scope": "both",
    "request_id": "test-123",
    "requested_at": "2026-01-01T00:00:00Z"
}
MARKER
    echo "$project_dir"
}

# Create a providers.toml with configurable content
write_profile() {
    local profile_path="$1"
    cat > "$profile_path"
}

# Run the runner with a specific profile, return exit code and capture output
run_runner() {
    local project_dir="$1"
    local profile="$2"
    local marker="$project_dir/.cct/review/pending.json"
    local rc=0
    local output
    output=$(CCT_PROVIDER_PROFILE="$profile" bash "$RUNNER" "$marker" 2>&1) || rc=$?
    echo "$output"
    return "$rc"
}

# ══════════════════════════════════════════════════════════════
echo "=== TOML parsing ==="
# ══════════════════════════════════════════════════════════════

# Extract toml_get and toml_get_array for direct testing
TOML_HELPERS=$(sed -n '/^toml_get()/,/^}/p; /^toml_get_array()/,/^}/p' "$RUNNER")

toml_get_test() {
    local file="$1" section="$2" key="$3"
    eval "$TOML_HELPERS"
    toml_get "$file" "$section" "$key"
}

toml_get_array_test() {
    local file="$1" section="$2" key="$3"
    eval "$TOML_HELPERS"
    toml_get_array "$file" "$section" "$key"
}

TOML_FILE="$TMP/test.toml"
cat > "$TOML_FILE" << 'TOML'
[defaults]
peer_for.claude = "codex"
fallback_chain.claude = ["openai", "ollama", "gdx-spark"]

[providers.codex]
type = "cli"
model = "mock-reviewer-codex"
command = "jq -n --arg m 'mock-reviewer-codex' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; codex exec --color never -s read-only --skip-git-repo-check - < {review_request} 2>/dev/null"
timeout_sec = 300
healthcheck = "codex --version"

[providers.openai]
type = "openai-compatible"
base_url = "https://api.openai.com/v1"
api_key_env = "OPENAI_API_KEY"
model = "gpt-4o"
timeout_sec = 300

[providers.ollama]
type = "ollama"
model = "llama3"
host = "localhost:11434"
timeout_sec = 600

[providers.custom-ssh]
type = "custom"
model = "mock-reviewer-custom-ssh"
command = "jq -n --arg m 'mock-reviewer-custom-ssh' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; ssh gpubox 'python review.py --input {review_request}'"
timeout_sec = 900
TOML

# Basic key reads
VAL=$(toml_get_test "$TOML_FILE" "defaults" "peer_for.claude")
[[ "$VAL" == "codex" ]] && { echo "  PASS: toml_get defaults peer_for.claude"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get defaults peer_for.claude (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.codex" "type")
[[ "$VAL" == "cli" ]] && { echo "  PASS: toml_get cli type"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get cli type (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.openai" "type")
[[ "$VAL" == "openai-compatible" ]] && { echo "  PASS: toml_get openai-compatible type"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get openai-compatible type (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.openai" "base_url")
[[ "$VAL" == "https://api.openai.com/v1" ]] && { echo "  PASS: toml_get base_url"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get base_url (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.ollama" "type")
[[ "$VAL" == "ollama" ]] && { echo "  PASS: toml_get ollama type"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get ollama type (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.ollama" "host")
[[ "$VAL" == "localhost:11434" ]] && { echo "  PASS: toml_get ollama host"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get ollama host (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.custom-ssh" "type")
[[ "$VAL" == "custom" ]] && { echo "  PASS: toml_get custom type"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get custom type (got '$VAL')"; FAIL=$((FAIL+1)); }

VAL=$(toml_get_test "$TOML_FILE" "providers.nonexistent" "type")
[[ -z "$VAL" ]] && { echo "  PASS: toml_get missing provider returns empty"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get missing provider (got '$VAL')"; FAIL=$((FAIL+1)); }

# Array parsing
ARRAY=$(toml_get_array_test "$TOML_FILE" "defaults" "fallback_chain.claude")
FIRST=$(echo "$ARRAY" | head -1)
COUNT=$(echo "$ARRAY" | wc -l | tr -d ' ')
[[ "$FIRST" == "openai" ]] && { echo "  PASS: toml_get_array first element"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get_array first element (got '$FIRST')"; FAIL=$((FAIL+1)); }
[[ "$COUNT" == "3" ]] && { echo "  PASS: toml_get_array count"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get_array count (expected 3, got $COUNT)"; FAIL=$((FAIL+1)); }

EMPTY_ARRAY=$(toml_get_array_test "$TOML_FILE" "defaults" "fallback_chain.nonexistent")
[[ -z "$EMPTY_ARRAY" ]] && { echo "  PASS: toml_get_array missing key returns empty"; PASS=$((PASS+1)); } \
    || { echo "  FAIL: toml_get_array missing key (got '$EMPTY_ARRAY')"; FAIL=$((FAIL+1)); }

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== Runner guards ==="
# ══════════════════════════════════════════════════════════════

# No arguments
RC=0; bash "$RUNNER" 2>/dev/null || RC=$?
assert_exit "no arguments exits 1" 1 "$RC"

# Nonexistent marker
RC=0; bash "$RUNNER" "/nonexistent/marker.json" 2>/dev/null || RC=$?
assert_exit "nonexistent marker exits 1" 1 "$RC"

# Missing profile
PROJECT=$(setup_project)
RC=0
CCT_PROVIDER_PROFILE="/nonexistent/providers.toml" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>/dev/null || RC=$?
assert_exit "missing profile exits 1" 1 "$RC"

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== Provider type validation ==="
# ══════════════════════════════════════════════════════════════

# cli provider missing command
PROFILE="$TMP/cli-no-cmd.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "broken"
[providers.broken]
type = "cli"
model = "mock-reviewer-broken"
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "cli missing command exits 1" 1 "$RC"
assert_contains "cli missing command error message" "$OUTPUT" "No command template"

# openai-compatible missing base_url
PROFILE="$TMP/oai-no-url.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "broken"
[providers.broken]
type = "openai-compatible"
model = "gpt-4o"
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "openai-compatible missing base_url exits 1" 1 "$RC"
assert_contains "openai-compatible missing base_url error" "$OUTPUT" "No base_url"

# openai-compatible missing model
PROFILE="$TMP/oai-no-model.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "broken"
[providers.broken]
type = "openai-compatible"
base_url = "http://localhost:8000/v1"
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "openai-compatible missing model exits 1" 1 "$RC"
assert_contains "openai-compatible missing model error" "$OUTPUT" "No model"

# ollama missing model
PROFILE="$TMP/ollama-no-model.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "broken"
[providers.broken]
type = "ollama"
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "ollama missing model exits 1" 1 "$RC"
assert_contains "ollama missing model error" "$OUTPUT" "No model"

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== Type-based dispatch ==="
# ══════════════════════════════════════════════════════════════

# cli type dispatches via command template
PROFILE="$TMP/cli-dispatch.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "echo-provider"
[providers.echo-provider]
type = "cli"
model = "mock-reviewer-echo-provider"
command = "jq -n --arg m 'mock-reviewer-echo-provider' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'Review complete.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "cli dispatch succeeds" 0 "$RC"
assert_contains "cli dispatch produces artifact" "$OUTPUT" "Verdict: PASS"

# custom type dispatches via command template (same as cli)
PROFILE="$TMP/custom-dispatch.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "custom-echo"
[providers.custom-echo]
type = "custom"
model = "mock-reviewer-custom-echo"
command = "jq -n --arg m 'mock-reviewer-custom-echo' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'No issues found.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "custom dispatch succeeds" 0 "$RC"
assert_contains "custom dispatch produces artifact" "$OUTPUT" "Verdict: PASS"

# Legacy provider (no type field) defaults to cli
PROFILE="$TMP/legacy-dispatch.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "legacy"
[providers.legacy]
model = "mock-reviewer-legacy"
command = "jq -n --arg m 'mock-reviewer-legacy' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'Legacy review.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "legacy (no type) defaults to cli" 0 "$RC"
assert_contains "legacy dispatch produces artifact" "$OUTPUT" "Verdict: PASS"

# Unknown type is rejected
PROFILE="$TMP/unknown-type.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "badtype"
[providers.badtype]
model = "mock-reviewer-badtype"
type = "kubernetes"
command = "echo should not run"
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "unknown type exits 1" 1 "$RC"
assert_contains "unknown type error message" "$OUTPUT" "Unknown provider type"

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== Healthcheck and fallback chain ==="
# ══════════════════════════════════════════════════════════════

# Primary healthy — no fallback needed
PROFILE="$TMP/healthy-primary.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "primary"
fallback_chain.claude = ["fallback"]
[providers.primary]
type = "cli"
model = "mock-reviewer-primary"
command = "jq -n --arg m 'mock-reviewer-primary' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'Primary PASS'"
timeout_sec = 10
healthcheck = "true"
[providers.fallback]
type = "cli"
model = "mock-reviewer-fallback"
command = "jq -n --arg m 'mock-reviewer-fallback' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'Fallback PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "healthy primary succeeds" 0 "$RC"
assert_contains "healthy primary used" "$OUTPUT" "Running peer review via 'primary'"
assert_not_contains "fallback not triggered" "$OUTPUT" "trying fallback"

# Primary unhealthy, fallback healthy
PROFILE="$TMP/fallback-engage.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "dead-primary"
fallback_chain.claude = ["alive-fallback"]
[providers.dead-primary]
type = "cli"
model = "mock-reviewer-dead-primary"
command = "jq -n --arg m 'mock-reviewer-dead-primary' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
timeout_sec = 10
healthcheck = "false"
[providers.alive-fallback]
type = "cli"
model = "mock-reviewer-alive-fallback"
command = "jq -n --arg m 'mock-reviewer-alive-fallback' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'Fallback review PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "fallback engages on primary failure" 0 "$RC"
assert_contains "fallback chain walked" "$OUTPUT" "trying fallback"
assert_contains "fallback provider used" "$OUTPUT" "Running peer review via 'alive-fallback'"

# All providers unhealthy — error
PROFILE="$TMP/all-dead.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "dead1"
fallback_chain.claude = ["dead2", "dead3"]
[providers.dead1]
type = "cli"
model = "mock-reviewer-dead1"
command = "jq -n --arg m 'mock-reviewer-dead1' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
timeout_sec = 10
healthcheck = "false"
[providers.dead2]
type = "cli"
model = "mock-reviewer-dead2"
command = "jq -n --arg m 'mock-reviewer-dead2' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
timeout_sec = 10
healthcheck = "false"
[providers.dead3]
type = "cli"
model = "mock-reviewer-dead3"
command = "jq -n --arg m 'mock-reviewer-dead3' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
timeout_sec = 10
healthcheck = "false"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "all providers dead exits 1" 1 "$RC"
assert_contains "all-dead error message" "$OUTPUT" "All providers failed healthcheck"

# No fallback chain configured, primary unhealthy
PROFILE="$TMP/no-fallback.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "dead-only"
[providers.dead-only]
type = "cli"
model = "mock-reviewer-dead-only"
command = "jq -n --arg m 'mock-reviewer-dead-only' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
timeout_sec = 10
healthcheck = "false"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "no fallback chain, dead primary exits 1" 1 "$RC"

# Fallback chain with subject provider should skip self-review
PROFILE="$TMP/self-review-fallback.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "dead-peer"
fallback_chain.claude = ["claude", "real-fallback"]
[providers.dead-peer]
type = "cli"
model = "mock-reviewer-dead-peer"
command = "jq -n --arg m 'mock-reviewer-dead-peer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
timeout_sec = 10
healthcheck = "false"
[providers.claude]
type = "cli"
model = "mock-reviewer-claude"
command = "jq -n --arg m 'mock-reviewer-claude' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'self-review should not run'"
timeout_sec = 10
healthcheck = "true"
[providers.real-fallback]
type = "cli"
model = "mock-reviewer-real-fallback"
command = "jq -n --arg m 'mock-reviewer-real-fallback' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'Real fallback PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "fallback skips self-review candidate" 0 "$RC"
assert_contains "self-review skipped message" "$OUTPUT" "same as subject provider"
assert_contains "real fallback used" "$OUTPUT" "Running peer review via 'real-fallback'"

# Fingerprint reflects actual provider after fallback
PROFILE="$TMP/fingerprint-fallback.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "dead-primary"
fallback_chain.claude = ["alive-alt"]
[providers.dead-primary]
type = "cli"
model = "mock-reviewer-dead-primary"
command = "jq -n --arg m 'mock-reviewer-dead-primary' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'primary command'"
timeout_sec = 10
healthcheck = "false"
[providers.alive-alt]
type = "cli"
model = "mock-reviewer-alive-alt"
command = "jq -n --arg m 'mock-reviewer-alive-alt' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'Fallback PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
ARTIFACT="$PROJECT/specs/test-feature/collaboration/build-review.md"
if [[ -f "$ARTIFACT" ]]; then
    # Compute expected fingerprint from the fallback provider's config
    EXPECTED_CMD=$(awk '/^\[providers\.alive-alt\]/{f=1} f && /^command = /{sub(/^command = "/,""); sub(/"$/,""); print; exit}' "$PROFILE")
    EXPECTED_INPUT="cli:${EXPECTED_CMD}::mock-reviewer-alive-alt"
    if command -v shasum &>/dev/null; then
        EXPECTED_FP=$(echo "$EXPECTED_INPUT" | shasum -a 256 | cut -d' ' -f1)
    else
        EXPECTED_FP=$(echo "$EXPECTED_INPUT" | sha256sum | cut -d' ' -f1)
    fi
    ACTUAL_FP=$(grep 'runner_fingerprint:' "$ARTIFACT" | sed 's/.*: //')
    if [[ "$ACTUAL_FP" == "$EXPECTED_FP" ]]; then
        echo "  PASS: fingerprint matches fallback provider"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: fingerprint matches fallback provider (expected $EXPECTED_FP, got $ACTUAL_FP)"
        FAIL=$((FAIL + 1))
    fi
else
    echo "  FAIL: artifact not created for fingerprint test"
    FAIL=$((FAIL + 1))
fi

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== Artifact generation ==="
# ══════════════════════════════════════════════════════════════

# Verify collaboration artifact is written correctly
PROFILE="$TMP/artifact-test.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "test-reviewer"
[providers.test-reviewer]
type = "cli"
model = "mock-reviewer-test-reviewer"
command = "jq -n --arg m 'mock-reviewer-test-reviewer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' '## Summary' 'All good.' '' '## Blocking' 'None.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?

ARTIFACT="$PROJECT/specs/test-feature/collaboration/build-review.md"
if [[ -f "$ARTIFACT" ]]; then
    echo "  PASS: collaboration artifact created"
    PASS=$((PASS + 1))
else
    echo "  FAIL: collaboration artifact not found at $ARTIFACT"
    FAIL=$((FAIL + 1))
fi

if [[ -f "$ARTIFACT" ]]; then
    ARTIFACT_CONTENT=$(cat "$ARTIFACT")
    assert_contains "artifact has feature_id" "$ARTIFACT_CONTENT" "feature_id: test-feature"
    assert_contains "artifact has phase" "$ARTIFACT_CONTENT" "phase: build"
    assert_contains "artifact has verdict" "$ARTIFACT_CONTENT" "verdict: PASS"
    assert_contains "artifact has peer_provider" "$ARTIFACT_CONTENT" "peer_provider: test-reviewer"
    assert_contains "artifact has runner_fingerprint" "$ARTIFACT_CONTENT" "runner_fingerprint:"
fi

# #200: a provider that echoes its prompt must not verdict PASS.
# This runner's own request contains "A verdict: PASS, FAIL, or
# INCONCLUSIVE", and the old parser matched the bare word anywhere, so
# any prompt-echoing provider verdicted PASS unconditionally — on an
# artifact the auto-build driver hard-gates on.
PROFILE="$TMP/echoed-prompt.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "echo-reviewer"
[providers.echo-reviewer]
type = "cli"
model = "mock-reviewer-echo-reviewer"
command = "jq -n --arg m 'mock-reviewer-echo-reviewer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'user' 'Output Format' '4. A verdict: PASS, FAIL, or INCONCLUSIVE' '' 'reviewer' 'Found a real problem.' '' '### Verdict' 'FAIL'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" >/dev/null 2>&1 || true
ECHO_ARTIFACT="$PROJECT/specs/test-feature/collaboration/build-review.md"
if [[ -f "$ECHO_ARTIFACT" ]]; then
    assert_contains "echoed prompt does not forge a PASS verdict" \
        "$(cat "$ECHO_ARTIFACT")" "verdict: FAIL"
else
    echo "  FAIL: echoed-prompt artifact not created"
    FAIL=$((FAIL + 1))
fi

# No verdict section at all: fail closed, never PASS on a bare word.
PROFILE="$TMP/no-verdict.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "vague-reviewer"
[providers.vague-reviewer]
type = "cli"
model = "mock-reviewer-vague-reviewer"
command = "jq -n --arg m 'mock-reviewer-vague-reviewer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'The password handling looks fine to me.'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" >/dev/null 2>&1 || true
VAGUE_ARTIFACT="$PROJECT/specs/test-feature/collaboration/build-review.md"
if [[ -f "$VAGUE_ARTIFACT" ]]; then
    assert_contains "missing verdict section fails closed" \
        "$(cat "$VAGUE_ARTIFACT")" "verdict: INCONCLUSIVE"
else
    echo "  FAIL: no-verdict artifact not created"
    FAIL=$((FAIL + 1))
fi

# #200 P1: the echo can arrive AFTER the answer — stdout/stderr ordering
# under `2>&1` is not a contract. The request must be inert at ANY
# position, which is why it describes the verdict shape instead of
# showing one.
PROFILE="$TMP/echo-after-answer.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "tail-echo-reviewer"
[providers.tail-echo-reviewer]
type = "cli"
model = "mock-reviewer-tail-echo-reviewer"
command = "jq -n --arg m 'mock-reviewer-tail-echo-reviewer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'Found a real problem.' '' '### Verdict' 'FAIL' '' 'user' '4. A verdict, as the LAST section of your response.' 'Write a heading line consisting of three hash marks, a space, and the word Verdict.' 'On the next line write exactly one bare word: PASS, FAIL, or INCONCLUSIVE.'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" >/dev/null 2>&1 || true
TAIL_ARTIFACT="$PROJECT/specs/test-feature/collaboration/build-review.md"
if [[ -f "$TAIL_ARTIFACT" ]]; then
    assert_contains "prompt echo AFTER the answer does not forge a PASS" \
        "$(cat "$TAIL_ARTIFACT")" "verdict: FAIL"
else
    echo "  FAIL: tail-echo artifact not created"
    FAIL=$((FAIL + 1))
fi

# Echoing the REAL request verbatim must yield no verdict at all.
PROFILE="$TMP/cat-request.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "parrot-reviewer"
[providers.parrot-reviewer]
type = "cli"
model = "mock-reviewer-parrot-reviewer"
command = "jq -n --arg m 'mock-reviewer-parrot-reviewer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; cat {review_request}"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" >/dev/null 2>&1 || true
PARROT_ARTIFACT="$PROJECT/specs/test-feature/collaboration/build-review.md"
if [[ -f "$PARROT_ARTIFACT" ]]; then
    assert_contains "echoing the REAL request verbatim yields no verdict" \
        "$(cat "$PARROT_ARTIFACT")" "verdict: INCONCLUSIVE"
else
    echo "  FAIL: parrot artifact not created"
    FAIL=$((FAIL + 1))
fi

# Plan phase writes plan-consult.md
PROFILE="$TMP/plan-artifact.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "plan-reviewer"
[providers.plan-reviewer]
type = "cli"
model = "mock-reviewer-plan-reviewer"
command = "jq -n --arg m 'mock-reviewer-plan-reviewer' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'Plan review PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
PROJECT=$(setup_project)
# Override marker to plan phase
cat > "$PROJECT/.cct/review/pending.json" << 'MARKER'
{
    "feature_id": "test-feature",
    "phase": "plan",
    "target_ref": "main",
    "subject_provider": "claude",
    "subject_model": "mock-builder-model",
    "subject_model_status": "reported",
    "peer_provider": "",
    "review_scope": "design",
    "request_id": "test-456",
    "requested_at": "2026-01-01T00:00:00Z"
}
MARKER
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
PLAN_ARTIFACT="$PROJECT/specs/test-feature/collaboration/plan-consult.md"
if [[ -f "$PLAN_ARTIFACT" ]]; then
    echo "  PASS: plan artifact created as plan-consult.md"
    PASS=$((PASS + 1))
    PLAN_CONTENT=$(cat "$PLAN_ARTIFACT")
    assert_contains "plan artifact has mode consult" "$PLAN_CONTENT" "mode: consult"
else
    echo "  FAIL: plan artifact not found at $PLAN_ARTIFACT"
    FAIL=$((FAIL + 1))
fi

# Marker is cleaned up after run
PROJECT=$(setup_project)
PROFILE="$TMP/marker-cleanup.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "cleaner"
[providers.cleaner]
type = "cli"
model = "mock-reviewer-cleaner"
command = "jq -n --arg m 'mock-reviewer-cleaner' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
MARKER_PATH="$PROJECT/.cct/review/pending.json"
CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$MARKER_PATH" >/dev/null 2>&1 || true
if [[ ! -f "$MARKER_PATH" ]]; then
    echo "  PASS: marker cleaned up after successful run"
    PASS=$((PASS + 1))
else
    echo "  FAIL: marker not cleaned up"
    FAIL=$((FAIL + 1))
fi

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== Subject/peer identity ==="
# ══════════════════════════════════════════════════════════════

# Same subject and peer rejected
PROFILE="$TMP/same-identity.toml"
write_profile "$PROFILE" << 'TOML'
[defaults]
peer_for.claude = "claude"
[providers.claude]
type = "cli"
model = "mock-reviewer-claude"
command = "jq -n --arg m 'mock-reviewer-claude' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; echo 'should not run'"
healthcheck = "true"
TOML
PROJECT=$(setup_project)
RC=0; OUTPUT=$(CCT_PROVIDER_PROFILE="$PROFILE" bash "$RUNNER" "$PROJECT/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "same subject/peer rejected" 1 "$RC"
assert_contains "same identity error" "$OUTPUT" "Subject and peer provider are the same"

echo ""

# ══════════════════════════════════════════════════════════════
# ── the INSTALLED layout, not the repo layout ───────────────────────
#
# setup.sh copies peer-review-runner.sh to ~/.local/bin. The runner SOURCES
# scripts/lib/review-verdict.sh at startup and exits when it is absent, so
# installing the script alone shipped a copy that failed on first use:
#
#   Error: missing <bin>/lib/review-verdict.sh (verdict parser)
#
# Reproduced by copying the script on its own, which is what this pins. The
# provider adapters were already installed beside it; the lib was the only
# missing dependency.
echo ""
echo "=== installed layout ==="
INST=$(mktemp -d)
cp "$RUNNER" "$INST/peer-review-runner.sh"
cat > "$INST/marker.json" <<'MARKER'
{"feature_id":"demo","phase":"build","target_ref":"HEAD","subject_provider":"claude","subject_model":"mock-builder-model","subject_model_status":"reported"}
MARKER

# WITHOUT the lib: refuses, and says which file is missing.
_out=$(bash "$INST/peer-review-runner.sh" "$INST/marker.json" 2>&1 || true)
assert_contains "the runner alone refuses to run" "$_out" "review-verdict.sh"
assert_contains "…and names it as the verdict parser" "$_out" "verdict parser"

# WITH the lib beside it, as setup.sh now installs it: the whole path runs.
#
# A STUB PROVIDER, NOT A LIVE ONE. CI cannot reach a hosted API, and a test
# that needs one proves nothing where it matters. The `cli` type runs a
# command, so the stub prints a fixed review with a recognisable verdict and
# the runner parses it exactly as it would a real reviewer's.
mkdir -p "$INST/lib"
cp "$SCRIPT_DIR/../scripts/lib/review-verdict.sh" "$INST/lib/review-verdict.sh"
# WITH the parser but WITHOUT the home resolver (#411): refuses, names it.
_out=$(bash "$INST/peer-review-runner.sh" "$INST/marker.json" 2>&1 || true)
assert_contains "the runner without the home resolver refuses to run" "$_out" "cct-home.sh"
cp "$SCRIPT_DIR/../scripts/lib/cct-home.sh" "$INST/lib/cct-home.sh"

cat > "$INST/stub-review.sh" <<'STUB'
#!/usr/bin/env bash
cat <<'BODY'
## Summary
A stub reviewer. No findings.

### Verdict
PASS
BODY
STUB
chmod +x "$INST/stub-review.sh"

STUB_PROFILE="$TMP/installed-stub.toml"
write_profile "$STUB_PROFILE" <<PROFILE
[defaults]
peer_for.claude = "stubbed"
[providers.stubbed]
type = "cli"
model = "mock-reviewer-stubbed"
command = "jq -n --arg m 'mock-reviewer-stubbed' '{model:\$m}' > \$CCT_REVIEW_MODEL_FILE; $INST/stub-review.sh {review_request}"
timeout_sec = 60
healthcheck = "true"
PROFILE

STUB_PROJECT=$(setup_project)
_out2=$(CCT_PROVIDER_PROFILE="$STUB_PROFILE" \
    bash "$INST/peer-review-runner.sh" "$STUB_PROJECT/.cct/review/pending.json" 2>&1 || true)
assert_not_contains "with the lib beside it, it gets past the source check" "$_out2" "review-verdict.sh"
assert_contains "the stubbed reviewer's verdict is parsed" "$_out2" "PASS"
assert_exit "the artifact is written where the doc says" 0 \
    "$([[ -f "$STUB_PROJECT/specs/test-feature/collaboration/build-review.md" ]] && echo 0 || echo 1)"
assert_exit "the marker is consumed" 0 \
    "$([[ -f "$STUB_PROJECT/.cct/review/pending.json" ]] && echo 1 || echo 0)"

# AND setup.sh IS WHAT PUTS IT THERE — run, not grepped.
#
# The defect was that setup.sh did not copy the lib. Everything above builds
# the installed layout with its own `cp` lines, so it would keep passing with
# that copy deleted: it tests the RUNNER, not the INSTALL. A source grep is
# not enough either — tests/test-auto-build-loop.sh:5866 records the same
# lesson in this repo ("A source-grep here would pass with the sync branch
# broken (it did)").
#
# So setup.sh runs for real against an isolated HOME. It is interactive only
# in the backend choice, which "2" (tmux) answers.
INST_HOME=$(mktemp -d)
# Capture the status: swallowing it meant a setup.sh that FAILED outright
# would leave both files absent and the two assertions below would report
# "not installed" without ever saying the installer had died.
_setup_rc=0
_setup_out=$(printf '2\n' | HOME="$INST_HOME" bash "$SCRIPT_DIR/../adapters/claude-code/setup.sh" 2>&1) || _setup_rc=$?
assert_exit "setup.sh completes against an isolated HOME" 0 "$_setup_rc"
# The closing summary is part of what the installer tells the reader, so it is
# read here rather than discarded.
assert_contains "…and its summary names the runner it installed" \
    "$_setup_out" "peer-review-runner.sh  —"
assert_exit "setup.sh installs peer-review-runner.sh" 0 \
    "$([[ -f "$INST_HOME/.local/bin/peer-review-runner.sh" ]] && echo 0 || echo 1)"
assert_exit "setup.sh installs lib/review-verdict.sh BESIDE it" 0 \
    "$([[ -f "$INST_HOME/.local/bin/lib/review-verdict.sh" ]] && echo 0 || echo 1)"
# The installed pair is what must work, so the refusal is checked on it.
_inst_out=$(bash "$INST_HOME/.local/bin/peer-review-runner.sh" 2>&1 || true)
assert_not_contains "the INSTALLED runner does not fail on its verdict parser" \
    "$_inst_out" "verdict parser"

# #481: the installer writes no peer-review key into settings.json. Claude
# Code applies a settings env block over the environment it is started
# with, so a key there replaced whatever --peer-review passed.
_peer_env_keys() { jq -r '[(.env // {}) | keys[] | select(startswith("CCT_PEER_"))] | sort | join(" ")' "$1" 2>/dev/null; }
_inst_settings="$INST_HOME/.claude/settings.json"
assert_exit "a fresh install writes no peer-review key into settings.json" 0 \
    "$([[ -f "$_inst_settings" && -z "$(_peer_env_keys "$_inst_settings")" ]] && echo 0 || echo 1)"
# ...and an install over a file an earlier version wrote removes its
# defaults, leaving, and naming, a value someone changed.
_seeded=$(jq '.env += {"CCT_PEER_REVIEW_ENABLED": "false", "CCT_PEER_PROVIDER": "deepseek", "CCT_PEER_TRIGGER": "phase-complete"}' "$_inst_settings")
echo "$_seeded" > "$_inst_settings"
_setup_rc=0
_setup_out=$(printf '2\n' | HOME="$INST_HOME" bash "$SCRIPT_DIR/../adapters/claude-code/setup.sh" 2>&1) || _setup_rc=$?
assert_exit "setup.sh completes over an existing install" 0 "$_setup_rc"
assert_exit "…removing the peer-review defaults an earlier setup wrote" 0 \
    "$([[ "$(_peer_env_keys "$_inst_settings")" == "CCT_PEER_PROVIDER" ]] && echo 0 || echo 1)"
assert_contains "…and naming the value someone changed" \
    "$_setup_out" "sets CCT_PEER_PROVIDER in its env block"
rm -rf "$INST_HOME"
rm -rf "$INST"

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== installer: a broken install is repaired, or the install fails ==="
# ══════════════════════════════════════════════════════════════
#
# Skipping the pair governed only a FRESH install. Measured on the version
# before this section: with a runner already in ~/.local/bin and the parser
# missing from the checkout, setup.sh printed its [skip] notice, EXITED 0,
# left the unusable runner exactly where it was, and the closing summary
# still advertised it. Three cases pin the three halves of that.

# (1) AN EXISTING BROKEN INSTALL, complete checkout: the re-run repairs it.
BROKEN_HOME="$TMP/broken-home"
mkdir -p "$BROKEN_HOME/.local/bin"
printf '#!/usr/bin/env bash\necho stale\n' > "$BROKEN_HOME/.local/bin/peer-review-runner.sh"
chmod +x "$BROKEN_HOME/.local/bin/peer-review-runner.sh"
_broken_rc=0
printf '2\n' | HOME="$BROKEN_HOME" bash "$SCRIPT_DIR/../adapters/claude-code/setup.sh" \
    >/dev/null 2>&1 || _broken_rc=$?
assert_exit "a re-run over a broken install succeeds" 0 "$_broken_rc"
assert_exit "…and the parser it was missing is now beside the runner" 0 \
    "$([[ -f "$BROKEN_HOME/.local/bin/lib/review-verdict.sh" ]] && echo 0 || echo 1)"
# The stale one-liner must be REPLACED. An installer that treated an existing
# file as "already installed" would leave it, and the pair would still be
# broken in the other direction.
assert_contains "…and the stale runner was overwritten with the real one" \
    "$(cat "$BROKEN_HOME/.local/bin/peer-review-runner.sh")" "verdict parser"

# (2) A CHECKOUT WITHOUT THE PARSER: the install fails, nonzero.
#
# setup.sh resolves its source tree from its own path (`readlink -f "$0"`), so
# this case cannot be staged by copying the script somewhere else — it needs a
# checkout with the parser gone. The shipped lines are extracted and run with
# their two inputs supplied instead. The extraction is asserted FIRST: a sed
# range that stopped matching would run nothing at all and report success.
INSTALL_BLOCK=$(sed -n '/^PEER_RUNNER_INSTALLED=false$/,/^fi$/p' \
    "$SCRIPT_DIR/../adapters/claude-code/setup.sh")
assert_contains "the installer block was extracted" "$INSTALL_BLOCK" 'PEER_RUNNER_INSTALLED=true'
assert_contains "…including its refusal" "$INSTALL_BLOCK" 'cannot be installed'

FAKE_SCRIPTS="$TMP/checkout-without-parser/scripts"
mkdir -p "$FAKE_SCRIPTS"
cp "$RUNNER" "$FAKE_SCRIPTS/peer-review-runner.sh"   # lib/review-verdict.sh absent
FAKE_BIN="$TMP/fake-bin"
mkdir -p "$FAKE_BIN"
printf '#!/usr/bin/env bash\necho stale\n' > "$FAKE_BIN/peer-review-runner.sh"
_block_rc=0
_block_out=$(REPO_SCRIPTS="$FAKE_SCRIPTS" BIN_TARGET="$FAKE_BIN" \
    bash -c "$INSTALL_BLOCK" 2>&1) || _block_rc=$?
assert_exit "a checkout without the parser fails the install" 1 "$_block_rc"
assert_contains "…and names the parser it could not find" "$_block_out" "review-verdict.sh"
assert_contains "…and names the leftover copy that cannot start" \
    "$_block_out" "$FAKE_BIN/peer-review-runner.sh"
assert_exit "…and installs no parser over the top" 0 \
    "$([[ -f "$FAKE_BIN/lib/review-verdict.sh" ]] && echo 1 || echo 0)"

# (3) THE SUMMARY names the runner only when it was installed. Extracted for
# the same reason as (2): the case worth pinning is the one a full run of the
# real checkout cannot stage.
SUMMARY_BLOCK=$(sed -n '/^echo "Peer review scripts installed:"$/,/providers-health.sh    —/p' \
    "$SCRIPT_DIR/../adapters/claude-code/setup.sh")
# Both ends AND the guard: the range is anchored on two formatted echo lines,
# so a spacing change there could silently truncate it, and a truncated block
# that still mentioned providers-health.sh would pass a laxer check.
assert_contains "the summary block was extracted" "$SUMMARY_BLOCK" "providers-health.sh"
assert_contains "…with the gate that decides the runner line inside it" \
    "$SUMMARY_BLOCK" 'PEER_RUNNER_INSTALLED'
assert_not_contains "the summary is silent about a runner it did not install" \
    "$(PEER_RUNNER_INSTALLED=false bash -c "$SUMMARY_BLOCK")" "peer-review-runner.sh"
assert_contains "…and names it when it did install one" \
    "$(PEER_RUNNER_INSTALLED=true bash -c "$SUMMARY_BLOCK")" "peer-review-runner.sh"

echo ""

# ══════════════════════════════════════════════════════════════
echo "=== the documented standalone procedure, run as written ==="
# ══════════════════════════════════════════════════════════════
#
# The PR that documented this procedure claimed it had been run verbatim. It
# had not: the run used a marker nested three levels deep in a scratch
# directory, while the doc told the reader to put it at /tmp/pending.json —
# where PROJECT_DIR resolves to `/` and the run dies on
# `mkdir: //specs: Read-only file system` AFTER consuming the marker. What
# follows executes the commands docs/peer-review.md now prints.

DOC_REPO="$TMP/doc-repo"
PWD_LOG="$TMP/provider-cwd.txt"

cat > "$TMP/doc-stub.sh" <<STUB
#!/usr/bin/env bash
# Records the directory the provider was executed in. That directory is the
# only evidence of WHICH checkout a real reviewer would have read.
pwd > "$PWD_LOG"
cat <<'BODY'
## Summary
A stub reviewer. No findings.

### Verdict
PASS
BODY
STUB
chmod +x "$TMP/doc-stub.sh"

# The provider is named `deepseek` because THE DOC'S MARKER NAMES IT. Pointing
# that entry at the stub is what lets the doc's own JSON run unedited.
DOC_PROFILE="$TMP/doc-procedure.toml"
write_profile "$DOC_PROFILE" <<PROFILE
[defaults]
peer_for.claude = "deepseek"
[providers.deepseek]
type = "cli"
model = "mock-reviewer-deepseek"
command = "jq -n --arg m 'mock-reviewer-deepseek' '{model:\$m}' > \$CCT_REVIEW_MODEL_FILE; $TMP/doc-stub.sh {review_request}"
timeout_sec = 60
healthcheck = "true"
PROFILE

# THE COMMANDS COME OUT OF THE DOC, not out of this test. A hand-typed copy
# would keep passing after the doc drifted back to a path that cannot work —
# which is precisely what happened. The block is lifted from
# docs/peer-review.md, un-blockquoted, and executed.
DOC_BLOCK=$(awk '
    /^   > cd \/path\/to\/your\/repo$/ { inb = 1 }
    inb && /^   > ```$/ { exit }
    inb { line = $0; sub(/^   > /, "", line); print line }
' "$SCRIPT_DIR/../docs/peer-review.md")
assert_contains "the doc block was extracted" "$DOC_BLOCK" 'mkdir -p .cct/review'
assert_contains "…and it writes the marker where the runner requires it" \
    "$DOC_BLOCK" '.cct/review/pending.json'
# The `cd` is the awk range's start anchor, so a doc that dropped it would
# yield nothing — but say so as an assertion rather than leave it implied: the
# relative marker path below only resolves because the doc cds into the repo.
assert_contains "…and it cds into the repository first" "$DOC_BLOCK" 'cd /path/to/your/repo'

# TWO substitutions, both unavoidable: where the repository is, and where the
# runner lives. Everything else — the mkdir, the marker's path, its fields —
# runs as printed, and the two assertions below prove nothing else was left
# pointing at the reader's machine.
DOC_SCRIPT="$TMP/doc-procedure.sh"
printf '%s\n' "$DOC_BLOCK" \
    | sed -e "s#^cd /path/to/your/repo\$#cd '$DOC_REPO'#" \
          -e "s#^~/\.local/bin/peer-review-runner\.sh#'$RUNNER'#" > "$DOC_SCRIPT"
assert_not_contains "the placeholder repo path was substituted" \
    "$(cat "$DOC_SCRIPT")" '/path/to/your/repo'
assert_not_contains "…and the installed-runner path was substituted" \
    "$(cat "$DOC_SCRIPT")" '~/.local/bin'

# The repository exists; the .cct/review directory does NOT — the doc's own
# mkdir has to create it, which is the half that was missing.
mkdir -p "$DOC_REPO"
_doc_rc=0
_doc_out=$(CCT_PROVIDER_PROFILE="$DOC_PROFILE" bash "$DOC_SCRIPT" 2>&1) || _doc_rc=$?
assert_exit "the documented procedure succeeds" 0 "$_doc_rc"
assert_exit "…and writes the artifact under the marker's repo" 0 \
    "$([[ -f "$DOC_REPO/specs/my-feature/collaboration/build-review.md" ]] && echo 0 || echo 1)"
assert_exit "…and consumes the marker" 0 \
    "$([[ -f "$DOC_REPO/.cct/review/pending.json" ]] && echo 1 || echo 0)"

# THE REVIEW IS BOUND TO THE MARKER'S REPO, not to the directory the runner
# was called from. Before this, the provider ran via `bash -c` in the CALLER's
# cwd: measured as `provider ran in: …/elsewhere` while the artifact landed in
# `…/proj/specs/demo/collaboration` — a review of one checkout filed against
# another. The doc's procedure cds into the repo itself, so it cannot show
# this; the caller's directory has to differ, and an absolute marker path is
# the only way it can.
CWD_REPO="$TMP/cwd-repo"
CWD_ELSEWHERE="$TMP/cwd-elsewhere"
mkdir -p "$CWD_REPO/.cct/review" "$CWD_ELSEWHERE"
cat > "$CWD_REPO/.cct/review/pending.json" <<'JSON'
{
  "feature_id": "my-feature",
  "phase": "build",
  "target_ref": "HEAD",
  "subject_provider": "claude",
    "subject_model": "mock-builder-model",
    "subject_model_status": "reported",
  "peer_provider": "deepseek",
  "review_scope": "both"
}
JSON
rm -f "$PWD_LOG"
(cd "$CWD_ELSEWHERE" && CCT_PROVIDER_PROFILE="$DOC_PROFILE" \
    bash "$RUNNER" "$CWD_REPO/.cct/review/pending.json" >/dev/null 2>&1) || true
assert_exit "the provider ran in the marker's repo, not the caller's cwd" 0 \
    "$([[ "$(cat "$PWD_LOG" 2>/dev/null)" == "$CWD_REPO" ]] && echo 0 || echo 1)"

# A marker anywhere else is refused BEFORE it is consumed, so moving it is all
# the caller has to do.
BAD_MARKER="$TMP/not-a-review-dir/pending.json"
mkdir -p "$(dirname "$BAD_MARKER")"
cat > "$BAD_MARKER" <<'JSON'
{
  "feature_id": "my-feature",
  "phase": "build",
  "target_ref": "HEAD",
  "subject_provider": "claude",
    "subject_model": "mock-builder-model",
    "subject_model_status": "reported",
  "peer_provider": "deepseek",
  "review_scope": "both"
}
JSON
_bad_rc=0
_bad_out=$(CCT_PROVIDER_PROFILE="$DOC_PROFILE" bash "$RUNNER" "$BAD_MARKER" 2>&1) || _bad_rc=$?
assert_exit "a marker outside .cct/review is refused" 1 "$_bad_rc"
assert_contains "…and the message gives the location it requires" \
    "$_bad_out" "cct/review"
assert_exit "…and the marker is left in place" 0 \
    "$([[ -f "$BAD_MARKER" ]] && echo 0 || echo 1)"

echo ""

# ── Issue #667: model-based independence on the interactive path ──
COLLISION_PROFILE="$TMP/collision-reviewer.toml"
cat > "$COLLISION_PROFILE" << 'TOML'
[defaults]
peer_for.claude = "collision-reviewer"
[providers.collision-reviewer]
type = "cli"
model = "mock-builder-model"
command = "jq -n --arg m 'mock-builder-model' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'Looks good.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML

P=$(setup_project)
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$COLLISION_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: the same model under different labels is refused" 1 "$RC"
assert_contains "#667 peer: …naming the same model" "$OUT" "the same model as the builder model"
assert_exit "#667 peer: …no artifact is written" 0 "$([[ -f "$P/specs/test-feature/collaboration/build-review.md" ]] && echo 1 || echo 0)"
rm -rf "$P"

P=$(setup_project)
mkdir -p "$P/specs/test-feature"
printf '# Tasks\n\n## US1: Safe change\n' > "$P/specs/test-feature/tasks.md"
echo '{"review":{"allow_same_model":{"reason":"owner accepts one model"}}}' > "$P/specs/test-feature/automation.json"
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$COLLISION_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
ART="$P/specs/test-feature/collaboration/build-review.md"
assert_exit "#667 peer: the owner exception allows the same model" 0 "$RC"
assert_contains "#667 peer: …artifact front matter shows the exception" "$(cat "$ART" 2>/dev/null)" "independence: exception"
assert_contains "#667 peer: …and the reason" "$(cat "$ART" 2>/dev/null)" "same_model_exception_reason: owner accepts one model"
assert_contains "#667 peer: …and the body shows it" "$(cat "$ART" 2>/dev/null)" "Independence exception"
rm -rf "$P"

UNVERIFIED_PROFILE="$TMP/unverified-reviewer.toml"
cat > "$UNVERIFIED_PROFILE" << 'TOML'
[defaults]
peer_for.claude = "mock-reviewer"
[providers.mock-reviewer]
type = "cli"
model = "mock-reviewer-mock"
command = "jq -n --arg m 'mock-reviewer-mock' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'Looks good.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
P=$(setup_project)
jq 'del(.subject_model, .subject_model_status)' "$P/.cct/review/pending.json" > "$P/m" && mv "$P/m" "$P/.cct/review/pending.json"
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$UNVERIFIED_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: an unverified builder model fails closed" 1 "$RC"
assert_contains "#667 peer: …naming the unverified builder" "$OUT" "builder model 'unverified'"
assert_exit "#667 peer: …no artifact is written" 0 "$([[ -f "$P/specs/test-feature/collaboration/build-review.md" ]] && echo 1 || echo 0)"
rm -rf "$P"

P=$(setup_project)
mkdir -p "$P/specs/test-feature"
printf '# Tasks\n\n## US1: Safety change (R3)\n' > "$P/specs/test-feature/tasks.md"
echo '{"review":{"allow_same_model":{"reason":"owner accepts one model"}}}' > "$P/specs/test-feature/automation.json"
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$COLLISION_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: an R3 phase refuses the exception" 1 "$RC"
assert_contains "#667 peer: …saying R3 never allows it" "$OUT" "never allowed for an R3 phase"
assert_exit "#667 peer: …no artifact is written in R3" 0 "$([[ -f "$P/specs/test-feature/collaboration/build-review.md" ]] && echo 1 || echo 0)"
rm -rf "$P"

# R3 mapping follows the phase-to-group position (first '## US<n>:' group),
# not the heading number.
P=$(setup_project)
mkdir -p "$P/specs/test-feature"
printf '# Tasks\n\n## US4: Account deletion (R3)\n' > "$P/specs/test-feature/tasks.md"
echo '{"review":{"allow_same_model":{"reason":"owner accepts one model"}}}' > "$P/specs/test-feature/automation.json"
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$COLLISION_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: a first group headed US4 (R3) refuses the exception" 1 "$RC"
assert_contains "#667 peer: …saying R3 never allows it" "$OUT" "never allowed for an R3 phase"
rm -rf "$P"

# A config phases override cannot be mapped to the task group; refuse.
P=$(setup_project)
mkdir -p "$P/specs/test-feature"
printf '# Tasks\n\n## US1: Safe change\n' > "$P/specs/test-feature/tasks.md"
echo '{"phases":{"phases":["Only phase"]},"review":{"allow_same_model":{"reason":"owner accepts one model"}}}' > "$P/specs/test-feature/automation.json"
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$COLLISION_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: a config phases override refuses the exception" 1 "$RC"
assert_contains "#667 peer: …saying the task group cannot be mapped" "$OUT" "task group cannot be mapped for the R3 check"
rm -rf "$P"

# configured is not proof: a CLI that reports no model counts as unverified.
CONFIGURED_ONLY_PROFILE="$TMP/configured-only.toml"
cat > "$CONFIGURED_ONLY_PROFILE" << 'TOML'
[defaults]
peer_for.claude = "configured-only"
[providers.configured-only]
type = "cli"
model = "mock-reviewer-configured"
command = "printf '%s\n' 'Looks good.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
P=$(setup_project)
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$CONFIGURED_ONLY_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: an unreported configured CLI model is refused after the review" 1 "$RC"
assert_contains "#667 peer: …counts configured as unverified" "$OUT" "configured, not reported — counts as unverified"
assert_exit "#667 peer: …no artifact is written" 0 "$([[ -f "$P/specs/test-feature/collaboration/build-review.md" ]] && echo 1 || echo 0)"
rm -rf "$P"

# Model identity is compared, not spelling.
SPELL_PROFILE="$TMP/spell-reviewer.toml"
cat > "$SPELL_PROFILE" << 'TOML'
[defaults]
peer_for.claude = "spell-reviewer"
[providers.spell-reviewer]
type = "cli"
model = "anthropic/claude-opus-4-5-20250929"
command = "jq -n --arg m 'anthropic/claude-opus-4-5-20250929' '{model:$m}' > $CCT_REVIEW_MODEL_FILE; printf '%s\n' 'Looks good.' '' '### Verdict' 'PASS'"
timeout_sec = 10
healthcheck = "true"
TOML
P=$(setup_project)
jq '.subject_model = "claude-opus-4-5[1m]" | .subject_model_status = "reported"' "$P/.cct/review/pending.json" > "$P/m" && mv "$P/m" "$P/.cct/review/pending.json"
RC=0; OUT=$(CCT_PROVIDER_PROFILE="$SPELL_PROFILE" bash "$RUNNER" "$P/.cct/review/pending.json" 2>&1) || RC=$?
assert_exit "#667 peer: differently spelled names of the same model are refused" 1 "$RC"
assert_contains "#667 peer: …naming it the same model" "$OUT" "the same model as the builder model"
rm -rf "$P"

# Summary
# ══════════════════════════════════════════════════════════════

echo "========================================="
echo "  Results: $PASS passed, $FAIL failed"
echo "========================================="

if [[ "$PASS" -ne "$TEST_PEER_REVIEW_EXPECTED_PASS" ]]; then
    echo "  FAIL: assertion-count drift (expected $TEST_PEER_REVIEW_EXPECTED_PASS, got $PASS)"
    FAIL=$((FAIL + 1))
fi

if [[ $FAIL -gt 0 ]]; then
    exit 1
fi
exit 0
