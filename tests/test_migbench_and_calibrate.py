"""End-to-end structural, OpenAI-strict, sealing, and calibration tests for MigBench-v1 Dev & Test."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from cali.calibrate import (
    load_benchmark_contracts,
    run_calibration,
    seal_benchmark_manifest,
    validate_contract_integrity,
    write_calibration_artifacts,
)
from cali.contract import preflight_lint
from cali.killtest import verify_benchmark_manifest
from cali.runner import (
    SyntheticProfile,
    SyntheticQuantBackend,
    normalize_openai_strict_schema,
)

MIGDEV_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "migbench_v1" / "dev"
MIGTEST_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "migbench_v1" / "test"


def test_migbench_v1_dev_ten_contracts_integrity_and_openai_strict_ready() -> None:
    contracts = load_benchmark_contracts(MIGDEV_DIR)
    assert len(contracts) == 10

    total_seeds = 0
    domains = set()
    for c in contracts:
        domains.add(c.domain)
        assert validate_contract_integrity(c) == []
        assert preflight_lint(c) == [], f"Unexpected preflight warning in {c.id}"
        assert len(c.tools) >= 5
        assert len(c.seeds) == 4
        total_seeds += len(c.seeds)

        for t in c.tools:
            strict = normalize_openai_strict_schema(t.input_schema)
            assert strict["additionalProperties"] is False
            assert set(strict["required"]) == set((strict.get("properties") or {}).keys())

    assert total_seeds == 40
    assert len(domains) >= 9


def test_migbench_v1_test_thirty_contracts_integrity_disjoint_and_strict_ready() -> None:
    dev_contracts = load_benchmark_contracts(MIGDEV_DIR)
    test_contracts = load_benchmark_contracts(MIGTEST_DIR)
    assert len(test_contracts) == 30

    dev_ids = {c.id for c in dev_contracts}
    dev_seed_ids = {s.id for c in dev_contracts for s in c.seeds}
    test_ids: set[str] = set()
    test_seed_ids: set[str] = set()
    test_domains: set[str] = set()

    for c in test_contracts:
        assert c.id not in dev_ids, f"Test contract ID overlaps Dev: {c.id}"
        assert c.id not in test_ids, f"Duplicate Test contract ID: {c.id}"
        test_ids.add(c.id)
        test_domains.add(c.domain)
        assert validate_contract_integrity(c) == [], f"Integrity failure in {c.id}"
        assert preflight_lint(c) == [], f"Unexpected preflight warning in {c.id}"
        assert len(c.tools) >= 4, f"Too few tools in {c.id}"
        assert len(c.seeds) == 4, f"Expected 4 seeds in {c.id}"

        for s in c.seeds:
            assert s.id not in dev_seed_ids, f"Seed ID overlaps Dev: {s.id}"
            assert s.id not in test_seed_ids, f"Duplicate Test seed ID: {s.id}"
            test_seed_ids.add(s.id)

        for t in c.tools:
            strict = normalize_openai_strict_schema(t.input_schema)
            assert strict["additionalProperties"] is False
            assert set(strict["required"]) == set((strict.get("properties") or {}).keys())

    assert len(test_seed_ids) == 120
    assert len(test_domains) >= 28

    # Deterministic sanity check: zero-jitter synthetic baseline passes 100% of all 120 Test seeds
    cmap = {c.id: c for c in test_contracts}
    perfect = SyntheticQuantBackend("base-bf16", cmap, SyntheticProfile(base_jitter=0.0), rng_seed=7)
    cand = SyntheticQuantBackend("cand-int4", cmap, SyntheticProfile(base_jitter=0.20), rng_seed=8)
    rep = run_calibration(contracts=test_contracts, base_backend=perfect, cand_backend=cand, mode="synthetic")
    assert rep.total_seeds == 120
    assert rep.base_pass_rate == 1.0


def test_seal_and_verify_manifest_roundtrip(tmp_path: Path) -> None:
    copy_dir = tmp_path / "test_copy"
    shutil.copytree(MIGTEST_DIR, copy_dir)
    manifest_path = seal_benchmark_manifest(copy_dir, benchmark_name="migbench_v1_test")
    assert manifest_path.exists()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["contract_count"] == 30

    verified = verify_benchmark_manifest(copy_dir)
    assert len(verified) == 30


def test_calibration_e2e_sweet_spot_and_audit_verdicts(tmp_path: Path) -> None:
    contracts = load_benchmark_contracts(MIGDEV_DIR)
    cmap = {c.id: c for c in contracts}

    # 1. Calibrated sweet spot: baseline passes 100%, candidate drops ~22%
    base = SyntheticQuantBackend("base-bf16", cmap, SyntheticProfile(base_jitter=0.0), rng_seed=1)
    cand = SyntheticQuantBackend("cand-int4", cmap, SyntheticProfile(base_jitter=0.25), rng_seed=2)
    rep = run_calibration(contracts=contracts, base_backend=base, cand_backend=cand, mode="synthetic")
    assert rep.total_seeds == 40
    assert rep.base_pass_rate == 1.0
    assert rep.total_regression_rate >= 0.08
    assert rep.verdict == "CALIBRATED_SWEET_SPOT"

    jp, mp = write_calibration_artifacts(rep, tmp_path / "cal_out")
    assert jp.exists() and mp.exists()
    assert "CALIBRATED_SWEET_SPOT" in mp.read_text(encoding="utf-8")

    # 2. Ambiguous / overly hard seeds where baseline itself fails > 15% -> NEEDS_SEED_AUDIT
    weak_base = SyntheticQuantBackend("weak-base", cmap, SyntheticProfile(base_jitter=0.30), rng_seed=3)
    rep_audit = run_calibration(
        contracts=contracts, base_backend=weak_base, cand_backend=cand, mode="synthetic"
    )
    assert rep_audit.base_pass_rate < 0.85
    assert rep_audit.verdict == "NEEDS_SEED_AUDIT"
