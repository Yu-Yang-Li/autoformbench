#!/usr/bin/env bash
# Build the official AutoformBench agent and clean-room verifier Docker images
# from the pinned upstream checkout, plus optional preinstalled PenguinHarness layer.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM_DIR="${1:-${REPO_ROOT}/upstream/autoformbench}"
WITH_PENGUIN_IMAGE="${WITH_PENGUIN_IMAGE:-0}"

AGENT_IMAGE="${AGENT_IMAGE:-autoformbench-agent:lean4.32.2-mathlib-905b9581}"
VERIFIER_IMAGE="${VERIFIER_IMAGE:-autoformbench-verifier:lean4.32.2-mathlib-905b9581}"
PENGUIN_AGENT_IMAGE="${PENGUIN_AGENT_IMAGE:-autoformbench-penguin-agent:lean4.32.2-mathlib-905b9581}"

if [[ ! -f "${UPSTREAM_DIR}/harbor/images/agent/Dockerfile" ]]; then
  echo "Upstream AutoformBench checkout not found at ${UPSTREAM_DIR}." >&2
  echo "Run: python3 scripts/prepare.py --split q75-54  (or pass --upstream <path>)" >&2
  exit 1
fi

echo "==> Building base agent image: ${AGENT_IMAGE}"
docker build \
  -f "${UPSTREAM_DIR}/harbor/images/agent/Dockerfile" \
  -t "${AGENT_IMAGE}" \
  "${UPSTREAM_DIR}"

echo "==> Building clean-room verifier image: ${VERIFIER_IMAGE}"
docker build \
  --build-arg "AGENT_IMAGE=${AGENT_IMAGE}" \
  -f "${UPSTREAM_DIR}/harbor/images/verifier/Dockerfile" \
  -t "${VERIFIER_IMAGE}" \
  "${UPSTREAM_DIR}"

if [[ "${WITH_PENGUIN_IMAGE}" == "1" ]]; then
  echo "==> Building preinstalled PenguinHarness agent image: ${PENGUIN_AGENT_IMAGE}"
  docker build \
    --build-arg "AGENT_IMAGE=${AGENT_IMAGE}" \
    -f "${REPO_ROOT}/docker/Dockerfile.penguin-agent" \
    -t "${PENGUIN_AGENT_IMAGE}" \
    "${REPO_ROOT}"
fi

echo "==> Images ready:"
docker images --format "table {{.Repository}}:{{.Tag}}\t{{.Size}}" | grep -E "autoformbench-(agent|verifier|penguin-agent)" || true
