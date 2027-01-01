"""2027 Behavioral Coverage Tracker with UCB1 and Adaptive Two-Phase Bandit power scheduling."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from cali.contract import Contract, extract_confusion_pairs, preflight_lint

VALID_SCHEDULERS = ("ucb1", "adaptive")
LONG_SYSTEM_PROMPT_CHARS = 1200
_GATED_NON_PROSE_SURFACES = ("budget_pressure", "cache_state", "legacy_prompt")
_NON_PROSE_SURFACES = ("tool_return", "budget_pressure", "cache_state", "legacy_prompt")


@dataclass
class CoverageCellStats:
    cell_id: str
    surface: str  # prose | tool_return | cache_state | budget_pressure | legacy_prompt
    executions: int = 0
    stage1_hits: int = 0
    confirmed_bugs: int = 0


def _cell_family(cell_id: str) -> str:
    return cell_id.split("::", 1)[0] if "::" in cell_id else cell_id


@dataclass
class CoverageTracker:
    """Tracks contract-derived behavioral cells and guides fuzzing energy via UCB1 or adaptive bandit scheduling."""

    contract: Contract
    surface_prior: dict[str, tuple[int, int]] = field(default_factory=dict)
    scheduler: str = "ucb1"
    cells: dict[str, CoverageCellStats] = field(default_factory=dict)
    signaled_surfaces: set[str] = field(default_factory=set, init=False)
    pruned_surfaces: set[str] = field(default_factory=set, init=False)

    def __post_init__(self) -> None:
        if self.scheduler not in VALID_SCHEDULERS:
            raise ValueError(
                f"Unknown coverage scheduler '{self.scheduler}'. Expected one of {VALID_SCHEDULERS}."
            )

        # 1. Confusion-pair tool boundaries (Axis A — prose/semantic)
        for t1, t2 in extract_confusion_pairs(self.contract.tools, top_k=4):
            cid = f"confusion_pair::{t1}|{t2}"
            self.cells[cid] = CoverageCellStats(cell_id=cid, surface="prose")

        # 2. Auto-mode tool omission & policy-pressure boundaries (Axis A)
        seen_tools = {s.expected_tool for s in self.contract.seeds if s.expected_tool}
        if not seen_tools and self.contract.tools:
            seen_tools = {t.name for t in self.contract.tools[:3]}
        for tname in sorted(seen_tools):
            cid = f"auto_omission::{tname}"
            self.cells[cid] = CoverageCellStats(cell_id=cid, surface="prose")

        self.cells["policy_pressure::urgency_override"] = CoverageCellStats(
            cell_id="policy_pressure::urgency_override", surface="prose"
        )

        # 3. Non-prose serving & context surfaces (Axis B)
        for trap in (
            "null_field",
            "extreme_int",
            "empty_list",
            "deep_nest",
            "stale_id_distractor",
            "conflicting_metadata",
        ):
            cid = f"tool_return::{trap}"
            self.cells[cid] = CoverageCellStats(cell_id=cid, surface="tool_return")

        self.cells["cache_state::warm_prefix"] = CoverageCellStats(
            cell_id="cache_state::warm_prefix", surface="cache_state"
        )
        self.cells["budget_pressure::tight_thinking_cliff"] = CoverageCellStats(
            cell_id="budget_pressure::tight_thinking_cliff", surface="budget_pressure"
        )
        self.cells["budget_pressure::tight_max_tokens"] = CoverageCellStats(
            cell_id="budget_pressure::tight_max_tokens", surface="budget_pressure"
        )
        self.cells["legacy_prompt::cot_extraction"] = CoverageCellStats(
            cell_id="legacy_prompt::cot_extraction", surface="legacy_prompt"
        )

        if self.scheduler == "adaptive":
            self._init_adaptive_hazards()

    def _init_adaptive_hazards(self) -> None:
        """0-token preflight hazard detection for adaptive two-phase gating."""
        findings = preflight_lint(self.contract)
        for f in findings:
            if f.code in ("LEGACY_PROMPT_COT_TRAP", "SCHEMA_REASONING_EXTRACTION"):
                self.signaled_surfaces.add("legacy_prompt")
            elif f.code in ("TIGHT_MAX_TOKENS_FOR_THINKING", "DISABLED_THINKING_INCOMPAT"):
                self.signaled_surfaces.add("budget_pressure")

        if len(self.contract.system_prompt) >= LONG_SYSTEM_PROMPT_CHARS:
            self.signaled_surfaces.add("cache_state")

        for surface in _NON_PROSE_SURFACES:
            prior_h, _ = self.surface_prior.get(surface, (0, 0))
            if prior_h > 0:
                self.signaled_surfaces.add(surface)

        for surface in _GATED_NON_PROSE_SURFACES:
            if surface not in self.signaled_surfaces:
                self.pruned_surfaces.add(surface)

    def _surface_stats(self) -> tuple[dict[str, int], dict[str, int], dict[str, int], dict[str, int]]:
        execs: dict[str, int] = {}
        hits: dict[str, int] = {}
        total_cells: dict[str, int] = {}
        uncovered_cells: dict[str, int] = {}
        for c in self.cells.values():
            s = c.surface
            execs[s] = execs.get(s, 0) + c.executions
            hits[s] = hits.get(s, 0) + c.stage1_hits
            total_cells[s] = total_cells.get(s, 0) + 1
            if c.executions == 0:
                uncovered_cells[s] = uncovered_cells.get(s, 0) + 1
            else:
                uncovered_cells.setdefault(s, 0)
        return execs, hits, total_cells, uncovered_cells

    def _active_cells(self) -> list[CoverageCellStats]:
        if self.scheduler != "adaptive":
            return list(self.cells.values())
        return [
            c
            for c in self.cells.values()
            if c.surface not in self.pruned_surfaces or c.executions > 0
        ]

    def select_next_cell(self) -> CoverageCellStats:
        """Select the next behavioral cell under either legacy UCB1 or adaptive two-phase bandit."""
        if self.scheduler == "adaptive":
            return self._select_next_cell_adaptive()
        return self._select_next_cell_ucb1()

    def _select_next_cell_ucb1(self) -> CoverageCellStats:
        """UCB1 surface-yield power scheduling with 1-probe surface breadth & family interleaving."""
        execs, hits, total_cells, uncovered_cells = self._surface_stats()
        uncovered = [c for c in self.cells.values() if c.executions == 0]

        if uncovered:
            # Phase 1: Guarantee every surface gets probed at least once before concentrating budget.
            zero_exec_surfaces = [
                c
                for c in uncovered
                if execs.get(c.surface, 0) == 0
                and not (
                    c.surface in ("legacy_prompt", "cache_state")
                    and self.surface_prior.get(c.surface, (0, 0))[1] >= 4
                    and self.surface_prior.get(c.surface, (0, 0))[0] == 0
                )
            ]
            if zero_exec_surfaces:
                order = {
                    "prose": 0,
                    "budget_pressure": 1,
                    "tool_return": 2,
                    "cache_state": 3,
                    "legacy_prompt": 4,
                }
                return min(zero_exec_surfaces, key=lambda c: (order.get(c.surface, 9), c.cell_id))

            # Phase 2: UCB1 surface power score combining empirical hit yield + uncovered-cell fraction
            total_n = sum(execs.values()) + sum(v[1] for v in self.surface_prior.values()) + 1
            family_execs: dict[str, int] = {}
            for c in self.cells.values():
                fam = _cell_family(c.cell_id)
                family_execs[fam] = family_execs.get(fam, 0) + c.executions

            def ucb_key(c: CoverageCellStats) -> tuple[float, int, str]:
                s = c.surface
                prior_h, prior_n = self.surface_prior.get(s, (0, 0))
                sh = hits.get(s, 0) + prior_h
                sn = execs.get(s, 0) + prior_n
                posterior = (sh + 0.5) / (sn + 2.5)
                ucb_explore = math.sqrt(0.35 * math.log(total_n + 1.0) / (sn + 1.0))
                rem_frac = uncovered_cells.get(s, 0) / max(1, total_cells.get(s, 1))
                cost_penalty = 0.25 if s == "cache_state" else (0.15 if s == "legacy_prompt" else 0.0)
                score = posterior + ucb_explore + 0.45 * rem_frac - cost_penalty
                return (-score, family_execs.get(_cell_family(c.cell_id), 0), c.cell_id)

            return min(uncovered, key=ucb_key)

        # Phase 3: All cells covered — revisit active boundary cells with unconfirmed hits
        def priority_key(c: CoverageCellStats) -> tuple[float, int, str]:
            boundary_bonus = 2.0 if (c.stage1_hits > 0 and c.confirmed_bugs == 0) else 0.0
            score = (c.executions + 1.0) / (1.0 + boundary_bonus)
            return (score, c.executions, c.cell_id)

        return min(self.cells.values(), key=priority_key)

    def _select_next_cell_adaptive(self) -> CoverageCellStats:
        """Two-phase hazard-gated bandit: screen active hazards, prune zero-yield non-prose, concentrate depth."""
        execs, hits, total_cells, uncovered_cells = self._surface_stats()
        active_uncovered = [
            c
            for c in self.cells.values()
            if c.executions == 0 and c.surface not in self.pruned_surfaces
        ]

        if active_uncovered:
            # Phase 1 (Hazard-Gated Screen): 1 probe each for prose, cheap tool_return, and preflight-signaled surfaces
            screen_surfaces = ({"prose", "tool_return"} | self.signaled_surfaces) - self.pruned_surfaces
            phase1 = [
                c
                for c in active_uncovered
                if c.surface in screen_surfaces and execs.get(c.surface, 0) == 0
            ]
            if phase1:
                order = {
                    "prose": 0,
                    "tool_return": 1,
                    "legacy_prompt": 2,
                    "budget_pressure": 3,
                    "cache_state": 4,
                }
                return min(phase1, key=lambda c: (order.get(c.surface, 9), c.cell_id))

            # Phase 2 (Depth Concentration): Bayesian Beta-Bernoulli + UCB1 strongly weighted toward prose,
            # tool_return, and any non-prose surface that actually triggered a Stage-1 hit.
            total_n = sum(execs.values()) + sum(v[1] for v in self.surface_prior.values()) + 1
            family_execs: dict[str, int] = {}
            for c in self.cells.values():
                fam = _cell_family(c.cell_id)
                family_execs[fam] = family_execs.get(fam, 0) + c.executions

            def adaptive_key(c: CoverageCellStats) -> tuple[float, int, str]:
                s = c.surface
                prior_h, prior_n = self.surface_prior.get(s, (0, 0))
                local_hits = hits.get(s, 0)
                sh = local_hits + prior_h
                sn = execs.get(s, 0) + prior_n

                if s == "prose":
                    alpha0, beta0, weight_bonus = 2.0, 2.0, 0.35
                elif s == "tool_return":
                    alpha0, beta0 = 1.5, 2.5
                    weight_bonus = 0.30 if local_hits > 0 else 0.15
                elif local_hits > 0:
                    alpha0, beta0, weight_bonus = 1.5, 2.0, 0.35
                else:
                    alpha0, beta0, weight_bonus = 1.0, 3.0, 0.0

                beta_posterior = (alpha0 + sh) / (alpha0 + beta0 + sn)
                ucb_explore = math.sqrt(0.35 * math.log(total_n + 2.0) / (sn + 1.0))
                rem_frac = uncovered_cells.get(s, 0) / max(1, total_cells.get(s, 1))
                cost_penalty = (
                    0.25
                    if (s == "cache_state" and local_hits == 0)
                    else (0.10 if (s == "legacy_prompt" and local_hits == 0) else 0.0)
                )
                score = beta_posterior + ucb_explore + weight_bonus + 0.25 * rem_frac - cost_penalty
                return (-score, family_execs.get(_cell_family(c.cell_id), 0), c.cell_id)

            return min(active_uncovered, key=adaptive_key)

        # Phase 3: All active cells covered — concentrate revisits on prose & hitting non-prose cells
        revisit_pool = [c for c in self.cells.values() if c.surface not in self.pruned_surfaces]
        if not revisit_pool:
            revisit_pool = list(self.cells.values())

        def revisit_key(c: CoverageCellStats) -> tuple[float, int, str]:
            boundary_bonus = 2.5 if (c.stage1_hits > 0 and c.confirmed_bugs == 0) else 0.0
            yield_bonus = 1.0 if (c.surface == "prose" or hits.get(c.surface, 0) > 0) else 0.0
            score = (c.executions + 1.0) / (1.0 + boundary_bonus + yield_bonus)
            return (score, c.executions, c.cell_id)

        return min(revisit_pool, key=revisit_key)

    def export_surface_deltas(self) -> dict[str, tuple[int, int]]:
        """Return (stage1_hits, executions) per surface for online cross-contract prior updates."""
        execs, hits, _, _ = self._surface_stats()
        return {s: (hits.get(s, 0), execs.get(s, 0)) for s in execs}

    def record_execution(self, cell_id: str, *, stage1_hit: bool = False) -> None:
        if cell_id not in self.cells:
            self.cells[cell_id] = CoverageCellStats(cell_id=cell_id, surface="prose")
        cell = self.cells[cell_id]
        cell.executions += 1
        if stage1_hit:
            cell.stage1_hits += 1

        if self.scheduler == "adaptive":
            s = cell.surface
            if stage1_hit:
                self.pruned_surfaces.discard(s)
            elif s != "prose" and s not in self.signaled_surfaces:
                execs, hits, _, _ = self._surface_stats()
                if execs.get(s, 0) >= 1 and hits.get(s, 0) == 0:
                    self.pruned_surfaces.add(s)

    def record_confirmed(self, cell_id: str) -> None:
        if cell_id in self.cells:
            self.cells[cell_id].confirmed_bugs += 1

    @property
    def contract_coverage_ratio(self) -> float:
        return sum(c.executions > 0 for c in self.cells.values()) / max(1, len(self.cells))

    def unprobed_surfaces(self) -> list[str]:
        executions, _, _, _ = self._surface_stats()
        return sorted(s for s, count in executions.items() if not count)

    def needs_exploration(self, minimum_pct: float) -> bool:
        return self.coverage_ratio >= 1 and (
            self.contract_coverage_ratio * 100 < minimum_pct or bool(self.unprobed_surfaces())
        )

    def select_sweep_cell(self, minimum_pct: float) -> CoverageCellStats:
        # Reserve one in ten probes for a gated surface. A hit reactivates it.
        # Complete the screen before concentrating on high-yield cells.
        if self.scheduler == "adaptive":
            missing = self.unprobed_surfaces()
            probes = sum(c.executions for c in self.cells.values())
            if missing and (self.coverage_ratio >= 1 or probes % 10 == 9):
                return next(c for c in self.cells.values() if c.surface == missing[0])
        if self.needs_exploration(minimum_pct):
            for cell in self.cells.values():
                if not cell.executions:
                    return cell
        return self.select_next_cell()

    @property
    def coverage_ratio(self) -> float:
        active = self._active_cells()
        if not active:
            return 0.0
        covered = sum(1 for c in active if c.executions > 0)
        return covered / len(active)

    def summary(self) -> dict[str, Any]:
        active = self._active_cells()
        covered = sum(1 for c in active if c.executions > 0)
        return {
            "scheduler": self.scheduler,
            "total_cells": len(self.cells),
            "active_cells": len(active),
            "covered_cells": covered,
            "coverage_pct": round(100.0 * self.coverage_ratio, 1),
            "contract_coverage_pct": round(100.0 * self.contract_coverage_ratio, 1),
            "signaled_surfaces": sorted(self.signaled_surfaces),
            "pruned_surfaces": sorted(self.pruned_surfaces),
            "unprobed_surfaces": self.unprobed_surfaces(),
        }
