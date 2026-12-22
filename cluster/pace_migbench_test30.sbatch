#!/bin/bash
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

set -euo pipefail
mkdir -p logs runs

# Node-local scratch hygiene (never thrash shared NFS/home)
export HF_HOME="${TMPDIR:-/tmp}/hf_cache_${SLURM_JOB_ID}"
export VLLM_CACHE_ROOT="${TMPDIR:-/tmp}/vllm_cache_${SLURM_JOB_ID}"
mkdir -p "$HF_HOME" "$VLLM_CACHE_ROOT"

VLLM_PY="${HOME}/scratch/vllm-env/bin/python"
BASE_MODEL="Qwen/Qwen3-32B"
CAND_MODEL="Qwen/Qwen3-32B-AWQ"

echo "[PACE] Starting vLLM Base ($BASE_MODEL) on GPU 0 (port 8001)..."
CUDA_VISIBLE_DEVICES=0 "$VLLM_PY" -m vllm.entrypoints.openai.api_server \
  --model "$BASE_MODEL" --dtype bfloat16 --port 8001 \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --enable-prefix-caching --max-model-len 16384 \
  > "logs/vllm_base_${SLURM_JOB_ID}.log" 2>&1 &
BASE_PID=$!

echo "[PACE] Starting vLLM Candidate ($CAND_MODEL, AWQ INT4 + FP8 KV) on GPU 1 (port 8002)..."
CUDA_VISIBLE_DEVICES=1 "$VLLM_PY" -m vllm.entrypoints.openai.api_server \
  --model "$CAND_MODEL" --quantization awq_marlin --kv-cache-dtype fp8 --port 8002 \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --enable-prefix-caching --max-model-len 16384 \
  > "logs/vllm_cand_${SLURM_JOB_ID}.log" 2>&1 &
CAND_PID=$!

trap 'kill $BASE_PID $CAND_PID 2>/dev/null || true' EXIT

for port in 8001 8002; do
  echo "[PACE] Waiting for vLLM on port $port..."
  for _ in $(seq 1 180); do
    if curl -sf "http://127.0.0.1:${port}/health" >/dev/null; then
      echo "[PACE] Port $port healthy."
      break
    fi
    sleep 5
  done
done

source .venv/bin/activate
export OPENAI_API_KEY="local-vllm"

# Run sealed 30-contract Hold-Out Test split (Regime 3: Open-Weight Quantization, $0 API cost!)
cali run-study \
  --benchmarks benchmarks/migbench_v1/test \
  --mode openai \
  --base-url "http://127.0.0.1:8001/v1" \
  --cand-url "http://127.0.0.1:8002/v1" \
  --base "$BASE_MODEL" \
  --cand "$CAND_MODEL" \
  --budget-tokens 35000 \
  --confirm-k 10 \
  --ddmin \
  --resume \
  --out runs/paper_rq1_test30_qwen3_bf16_to_awq_fp8kv

python scripts/analyze_paper_results.py
echo "[PACE] Done! Updated docs/paper_tables_combined.tex and web/src/data/observatoryData.json."
