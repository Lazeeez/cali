#!/usr/bin/env bash
#SBATCH --job-name=cali-test30-quant
#SBATCH --account=coc
#SBATCH --partition=ice-gpu
#SBATCH --qos=coc-ice
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --gres=gpu:h100:2
#SBATCH --time=06:00:00
#SBATCH --output=logs/cali_test30_%j.out
#SBATCH --error=logs/cali_test30_%j.err

# Strict node-local /tmp hygiene per cluster/AGENTS.md:
#   - All HF weights, vLLM caches, logs, and intermediate checkpoints stay in /tmp/cali-$SLURM_JOB_ID
#   - Only bounded final JSON/MD/TeX reports return to $RESULTS_DEST

set -euo pipefail

REPO_ROOT="${SLURM_SUBMIT_DIR:-$(pwd)}"
if [ -f "$REPO_ROOT/cluster/site.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$REPO_ROOT/cluster/site.env"
  set +a
fi

JOB_ID="${SLURM_JOB_ID:-local-$(date +%Y%m%d%H%M%S)}"
RESULTS_DEST="${CALI_RESULTS_DIR:-$REPO_ROOT/runs}/paper_rq1_test30_qwen3_bf16_to_awq_fp8kv"
BASE_MODEL="${BASE_MODEL:-Qwen/Qwen3-32B}"
CAND_MODEL="${CAND_MODEL:-Qwen/Qwen3-32B-AWQ}"
VLLM_PYTHON="${VLLM_PYTHON:-${HOME}/scratch/vllm-env/bin/python}"
CALI_PYTHON="${CALI_PYTHON:-$REPO_ROOT/.venv/bin/python}"

mkdir -p "$REPO_ROOT/logs" "$RESULTS_DEST"
test -w "$RESULTS_DEST" || { echo "ERROR: Cannot write to $RESULTS_DEST" >&2; exit 1; }

WORK_TMP="/tmp/cali-test30-${JOB_ID}"
mkdir -p "$WORK_TMP/hf" "$WORK_TMP/vllm" "$WORK_TMP/cache" "$WORK_TMP/out" "$WORK_TMP/logs"
export HF_HOME="$WORK_TMP/hf"
export VLLM_CACHE_ROOT="$WORK_TMP/vllm"
export XDG_CACHE_HOME="$WORK_TMP/cache"
export TMPDIR="$WORK_TMP"
export PYTHONPATH="$REPO_ROOT/src:${PYTHONPATH:-}"
export OPENAI_API_KEY="local-vllm"

# Seed resume checkpoint into node-local /tmp if a previous run exists
if [ -f "$RESULTS_DEST/checkpoint.json" ]; then
  cp -f "$RESULTS_DEST/checkpoint.json" "$WORK_TMP/out/checkpoint.json"
fi

BASE_PID=""
CAND_PID=""

cleanup_and_return() {
  local exit_code=$?
  echo "[PACE] Cleanup triggered (exit_code=${exit_code}); stopping vLLM servers..."
  [ -n "$BASE_PID" ] && kill "$BASE_PID" 2>/dev/null || true
  [ -n "$CAND_PID" ] && kill "$CAND_PID" 2>/dev/null || true
  wait 2>/dev/null || true

  if [ -d "$WORK_TMP/out" ]; then
    cp -f "$WORK_TMP/out/"*.json "$RESULTS_DEST/" 2>/dev/null || true
    cp -f "$WORK_TMP/out/"*.md "$RESULTS_DEST/" 2>/dev/null || true
    cp -f "$WORK_TMP/out/"*.tex "$RESULTS_DEST/" 2>/dev/null || true
  fi
  tail -n 200 "$WORK_TMP/logs/vllm_base.log" > "$RESULTS_DEST/vllm_base.tail.log" 2>/dev/null || true
  tail -n 200 "$WORK_TMP/logs/vllm_cand.log" > "$RESULTS_DEST/vllm_cand.tail.log" 2>/dev/null || true
  echo "[PACE] Bounded artifacts returned to: $RESULTS_DEST"
  rm -rf "$WORK_TMP" || true
  exit "$exit_code"
}
trap cleanup_and_return EXIT SIGTERM SIGINT

wait_for_vllm() {
  local url="$1"
  local label="$2"
  local pid="$3"
  for _ in $(seq 1 180); do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "[PACE] ERROR: ${label} process (pid=${pid}) exited unexpectedly." >&2
      return 1
    fi
    if curl -sf "${url}/models" >/dev/null 2>&1; then
      echo "[PACE] ${label} server ready on ${url}"
      return 0
    fi
    sleep 5
  done
  echo "[PACE] ERROR: ${label} failed to become ready on ${url}" >&2
  return 1
}

echo "[PACE] Starting vLLM Base ($BASE_MODEL) on GPU 0 (port 8001)..."
CUDA_VISIBLE_DEVICES=0 "$VLLM_PYTHON" -m vllm.entrypoints.openai.api_server \
  --model "$BASE_MODEL" --dtype bfloat16 --port 8001 \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --enable-prefix-caching --max-model-len 16384 \
  > "$WORK_TMP/logs/vllm_base.log" 2>&1 &
BASE_PID=$!

echo "[PACE] Starting vLLM Candidate ($CAND_MODEL, AWQ INT4 + FP8 KV) on GPU 1 (port 8002)..."
CUDA_VISIBLE_DEVICES=1 "$VLLM_PYTHON" -m vllm.entrypoints.openai.api_server \
  --model "$CAND_MODEL" --quantization awq_marlin --kv-cache-dtype fp8 --port 8002 \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --enable-prefix-caching --max-model-len 16384 \
  > "$WORK_TMP/logs/vllm_cand.log" 2>&1 &
CAND_PID=$!

wait_for_vllm "http://127.0.0.1:8001/v1" "BF16 baseline" "$BASE_PID"
wait_for_vllm "http://127.0.0.1:8002/v1" "AWQ-INT4 candidate" "$CAND_PID"

# Run sealed 30-contract Hold-Out Test split (Regime 3: Open-Weight Quantization, $0 API cost!)
"$CALI_PYTHON" -m cali.cli run-study \
  --benchmarks "$REPO_ROOT/benchmarks/migbench_v1/test" \
  --mode openai \
  --base-url "http://127.0.0.1:8001/v1" \
  --cand-url "http://127.0.0.1:8002/v1" \
  --base "$BASE_MODEL" \
  --cand "$CAND_MODEL" \
  --budget-tokens 35000 \
  --confirm-k 10 \
  --ddmin \
  --resume \
  --out "$WORK_TMP/out"

cp -f "$WORK_TMP/out/"*.json "$RESULTS_DEST/" 2>/dev/null || true
"$CALI_PYTHON" "$REPO_ROOT/scripts/analyze_paper_results.py"
echo "[PACE] Done! Updated docs/paper_tables_combined.tex and web/src/data/observatoryData.json."
