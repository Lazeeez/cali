"""2027 Behavioral Coverage Tracker with UCB1 adaptive cross-surface power scheduling."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from cali.contract import Contract, extract_confusion_pairs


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
    """Tracks contract-derived behavioral cells and guides fuzzing energy via UCB1 power scheduling."""

    contract: Contract
    surface_prior: dict[str, tuple[int, int]] = field(default_factory=dict)
    cells: dict[str, CoverageCellStats] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # 1. Confusion-pair tool boundaries (Axis A — prose/semantic)
        for t1, t2 in extract_confusion_pairs(self.contract.tools, top_k=4):
            cid = f"confusion_pair::{t1}__{t2}"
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

    def select_next_cell(self) -> CoverageCellStats:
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

    def export_surface_deltas(self) -> dict[str, tuple[int, int]]:
        """Return (stage1_hits, executions) per surface for online cross-contract prior updates."""
        execs, hits, _, _ = self._surface_stats()
        return {s: (hits.get(s, 0), execs.get(s, 0)) for s in execs}

    def record_execution(self, cell_id: str, *, stage1_hit: bool = False) -> None:
        if cell_id not in self.cells:
            self.cells[cell_id] = CoverageCellStats(cell_id=cell_id, surface="prose")
        self.cells[cell_id].executions += 1
        if stage1_hit:
            self.cells[cell_id].stage1_hits += 1

    def record_confirmed(self, cell_id: str) -> None:
        if cell_id in self.cells:
            self.cells[cell_id].confirmed_bugs += 1

    @property
    def coverage_ratio(self) -> float:
        if not self.cells:
            return 0.0
        covered = sum(1 for c in self.cells.values() if c.executions > 0)
        return covered / len(self.cells)

    def summary(self) -> dict[str, int | float]:
        covered = sum(1 for c in self.cells.values() if c.executions > 0)
        return {
            "total_cells": len(self.cells),
            "covered_cells": covered,
            "coverage_pct": round(100.0 * self.coverage_ratio, 1),
        }
