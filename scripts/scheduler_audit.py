"""Replay deterministic, conditional tool omissions and clean controls without live API calls."""
import argparse
import json
import random
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from cali.calibrate import load_benchmark_contracts
from cali.coverage import CoverageTracker
from cali.oracle import evaluate_pair
from cali.runner import SyntheticProfile, SyntheticQuantBackend
from cali.sweep import run_sweep

BUDGET = 60_000
CONTRACTS = Path(__file__).resolve().parents[1] / "benchmarks/migbench_v1/test"


class OmitOnSurface:
    def __init__(self, backend, cells, probability, seed):
        self.backend, self.cells = backend, cells
        self.name, self.capabilities = backend.name, backend.capabilities
        self.omitted = []
        self.exercised = False
        self.opportunities = 0
        self.probability = probability
        self.rng = random.Random(seed)

    def invoke(self, test_input, *args, **kwargs):
        result = self.backend.invoke(test_input, *args, **kwargs)
        if test_input.coverage_cell in self.cells and result.tool_calls:
            self.opportunities += 1
            if self.rng.random() >= self.probability:
                return result
            omission = replace(result, tool_calls=[], text="Please clarify.")
            self.omitted.append(omission)
            return omission
        return result

    def observe_pair(self, test_input, base, candidate, *args, **kwargs):
        # Cache setup issues additional calls. Only an omission that reached
        # the paired oracle can count as a missed regression.
        if any(candidate is response for response in self.omitted):
            self.exercised = True
        return evaluate_pair(test_input, base, candidate, *args, **kwargs)


def measure(probability=1.0, seed=42, require_clean_screen=False):
    if not 0 <= probability <= 1:
        raise ValueError("omission probability must be in [0, 1]")
    contracts = load_benchmark_contracts(CONTRACTS)
    if not contracts:
        raise RuntimeError("No held-out contracts")
    # The ledger bills completed calls. Report overrun separately from detection.
    report = {"token_budget_per_candidate": BUDGET, "contracts": len(contracts),
              "omission_probability": probability, "seed": seed, "require_clean_screen": require_clean_screen}
    profile = SyntheticProfile(base_jitter=0, cost_per_1m_in=1, cost_per_1m_out=5)
    for scheduler in ("adaptive", "ucb1"):
        confirmed = missed = unexercised = alarms = tokens = inconclusive = 0
        rows = []
        for i, contract in enumerate(contracts):
            cells = CoverageTracker(contract).cells
            surfaces = sorted({cell.surface for cell in cells.values()})
            target = surfaces[i % len(surfaces)]

            def model(name, contract=contract):
                return SyntheticQuantBackend(name, {contract.id: contract}, profile, rng_seed=71)

            changed = OmitOnSurface(model("omission"), {c.cell_id for c in cells.values() if c.surface == target},
                                    probability, seed + i)
            with patch("cali.sweep.evaluate_pair", changed.observe_pair):
                cert = run_sweep(contract=contract, base_backend=model("baseline"),
                                 candidate_backends=[changed, model("control")], scheduler=scheduler,
                                 rng_seed=seed, budget_tokens_per_candidate=BUDGET, enable_ddmin=False,
                                 require_clean_screen=require_clean_screen,
                                 hybrid_scenarios_n=0)
            results = {entry["candidate_name"]: entry for entry in cert["candidates"]}
            fault, clean = results["omission"], results["control"]
            detected = fault["confirmed_regression_count"] > 0
            confirmed += changed.exercised and detected
            missed += changed.exercised and not detected
            unexercised += not changed.exercised
            alarms += clean["confirmed_regression_count"] > 0
            inconclusive += clean["verdict"] == "INCONCLUSIVE"
            tokens += fault["total_tokens"]
            rows.append(dict(contract=contract.id, surface=target, exercised=changed.exercised,
                             omissions=len(changed.omitted), screening_hits=fault["stage1_hits"],
                             opportunities=changed.opportunities, fault_verdict=fault["verdict"],
                             detected=detected, control=clean["verdict"], tokens=fault["total_tokens"]))
        report[scheduler] = dict(confirmed=confirmed, missed_after_trigger=missed,
                                 never_triggered=unexercised, false_alarms=alarms,
                                 no_opportunity=sum(row["opportunities"] == 0 for row in rows),
                                 setup_only=sum(bool(row["omissions"]) and not row["exercised"] for row in rows),
                                 confirmed_without_trigger=sum(
                                     row["detected"] and not row["exercised"] for row in rows
                                 ),
                                 positive_verdict_after_miss=sum(
                                     row["exercised"] and not row["detected"]
                                     and row["fault_verdict"] in ("SAFE_RECOMMENDED", "PASS_WITH_UCB") for row in rows
                                 ),
                                 inconclusive_controls=inconclusive,
                                 fault_runs_over_budget=sum(row["tokens"] > BUDGET for row in rows),
                                 max_fault_overrun_tokens=max(0, max(row["tokens"] for row in rows) - BUDGET),
                                 tokens_per_detected_scenario=round(tokens / confirmed) if confirmed else None,
                                 details=rows)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probability", type=float, default=1.0, help="omission rate per eligible tool call")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--require-clean-screen", action="store_true")
    args = parser.parse_args()
    print(json.dumps(measure(args.probability, args.seed, args.require_clean_screen), indent=2, allow_nan=False))
