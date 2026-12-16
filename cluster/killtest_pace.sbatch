#!/usr/bin/env bash
#SBATCH --job-name=cali-killtest
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --gres=gpu:H100:2
#SBATCH --time=04:00:00
#SBATCH --output=cali-killtest-%j.out

# Cali 48-Hour Pre-Build Kill-Test on Georgia Tech PACE
# Strict node-local /tmp hygiene per cluster/AGENTS.md:
#   - All HF weights, vLLM caches, logs, and working outputs stay in /tmp/cali-$SLURM_JOB_ID
#   - Only bounded final JSON/MD reports return to ~/cali-results/$SLURM_JOB_ID

set -euo pipefail

REPO_ROOT="${SLURM_SUBMIT_DIR:-$(pwd)}"
if [ -f "$REPO_ROOT/cluster/site.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$REPO_ROOT/cluster/site.env"
  set +a
fi

JOB_ID="${SLURM_JOB_ID:-local-$(date +%Y%m%d%H%M%S)}"
RESULTS_DEST="${CALI_RESULTS_DIR:-$HOME/cali-results}/killtest-${JOB_ID}"
BASE_MODEL="${BASE_MODEL:-Qwen/Qwen3-32B}"
CAND_MODEL="${CAND_MODEL:-Qwen/Qwen3-32B-AWQ}"
BUDGET_TOKENS="${BUDGET_TOKENS:-250000}"
DECODING_MODE="${DECODING_MODE:-fsm_constrained}"

# 1. Verify small persistent return destination BEFORE expensive GPU work
mkdir -p "$RESULTS_DEST"
test -w "$RESULTS_DEST" || { echo "ERROR: Cannot write to $RESULTS_DEST" >&2; exit 1; }

# 2. Allocate strictly node-local /tmp workspace for weights, caches, and logs
WORK_TMP="/tmp/cali-${JOB_ID}"
mkdir -p "$WORK_TMP/hf" "$WORK_TMP/vllm" "$WORK_TMP/out" "$WORK_TMP/logs"
export HF_HOME="$WORK_TMP/hf"
export VLLM_CACHE_ROOT="$WORK_TMP/vllm"
export XDG_CACHE_HOME="$WORK_TMP/cache"
export TMPDIR="$WORK_TMP"
export PYTHONPATH="$REPO_ROOT/src:${PYTHONPATH:-}"

PID_BASE=""
PID_CAND=""

cleanup_and_return() {
  local exit_code=$?
  echo "[cali] Cleanup triggered (exit_code=${exit_code}); stopping vLLM servers..."
  [ -n "$PID_BASE" ] && kill "$PID_BASE" 2>/dev/null || true
  [ -n "$PID_CAND" ] && kill "$PID_CAND" 2>/dev/null || true
  wait 2>/dev/null || true

  # Atomically return bounded final/partial artifacts to persistent storage
  if [ -d "$WORK_TMP/out" ]; then
    cp -f "$WORK_TMP/out/"*.json "$RESULTS_DEST/" 2>/dev/null || true
    cp -f "$WORK_TMP/out/"*.md "$RESULTS_DEST/" 2>/dev/null || true
  fi
  tail -n 200 "$WORK_TMP/logs/vllm_base.log" > "$RESULTS_DEST/vllm_base.tail.log" 2>/dev/null || true
  tail -n 200 "$WORK_TMP/logs/vllm_cand.log" > "$RESULTS_DEST/vllm_cand.tail.log" 2>/dev/null || true
  echo "[cali] Bounded artifacts returned to: $RESULTS_DEST"
  rm -rf "$WORK_TMP" || true
  exit "$exit_code"
}
trap cleanup_and_return EXIT SIGTERM SIGINT

wait_for_vllm() {
  local url="$1"
  local label="$2"
  for i in $(seq 1 180); do
    if curl -sf "${url}/models" >/dev/null 2>&1; then
      echo "[cali] ${label} server ready on ${url}"
      return 0
    fi
    sleep 5
  done
  echo "[cali] ERROR: ${label} failed to become ready on ${url}" >&2
  return 1
}

echo "[cali] Starting baseline BF16 server (${BASE_MODEL}) on GPU 0 (port 8000)..."
CUDA_VISIBLE_DEVICES=0 python3 -m vllm.entrypoints.openai.api_server \
  --model "$BASE_MODEL" \
  --dtype bfloat16 \
  --port 8000 \
  --enable-prefix-caching \
  --enable-auto-tool-choice \
  --tool-call-parser hermes \
  --guided-decoding-backend xgrammar \
  --gpu-memory-utilization 0.90 \
  > "$WORK_TMP/logs/vllm_base.log" 2>&1 &
PID_BASE=$!

echo "[cali] Starting candidate AWQ-INT4 server (${CAND_MODEL}) on GPU 1 (port 8001)..."
CUDA_VISIBLE_DEVICES=1 python3 -m vllm.entrypoints.openai.api_server \
  --model "$CAND_MODEL" \
  --quantization awq \
  --port 8001 \
  --enable-prefix-caching \
  --enable-auto-tool-choice \
  --tool-call-parser hermes \
  --guided-decoding-backend xgrammar \
  --gpu-memory-utilization 0.90 \
  > "$WORK_TMP/logs/vllm_cand.log" 2>&1 &
PID_CAND=$!

wait_for_vllm "http://127.0.0.1:8000/v1" "BF16 baseline"
wait_for_vllm "http://127.0.0.1:8001/v1" "AWQ-INT4 candidate"

echo "[cali] Running matched-budget 48-hour kill-test across 5 sealed MCP contracts..."
python3 -m cali.cli killtest \
  --benchmarks "$REPO_ROOT/benchmarks/killtest_mcp_v1" \
  --mode openai \
  --base-url "http://127.0.0.1:8000/v1" --base-model "$BASE_MODEL" \
  --cand-url "http://127.0.0.1:8001/v1" --cand-model "$CAND_MODEL" \
  --gen-url  "http://127.0.0.1:8000/v1" --gen-model  "$BASE_MODEL" \
  --decoding-mode "$DECODING_MODE" \
  --budget-tokens "$BUDGET_TOKENS" \
  --confirm-k 12 \
  --out "$WORK_TMP/out"

echo "[cali] Kill-test completed successfully."
