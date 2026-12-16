"""2027 Behavioral Coverage Tracker for coverage-guided differential fuzzing."""

from __future__ import annotations

from dataclasses import dataclass, field

from cali.contract import Contract, extract_confusion_pairs


@dataclass
class CoverageCellStats:
    cell_id: str
    surface: str  # "prose" | "tool_return" | "cache_state" | "budget_pressure" | "legacy_prompt"
    executions: int = 0
    stage1_hits: int = 0
    confirmed_bugs: int = 0


@dataclass
class CoverageTracker:
    """Tracks contract-derived behavioral cells and guides fuzzing energy allocation."""

    contract: Contract
    cells: dict[str, CoverageCellStats] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # 1. Confusion-pair tool boundaries (Axis A — prose/semantic)
        for t1, t2 in extract_confusion_pairs(self.contract.tools, top_k=6):
            cid = f"confusion_pair::{t1}__{t2}"
            self.cells[cid] = CoverageCellStats(cell_id=cid, surface="prose")

        # 2. Auto-mode tool omission boundaries per seed expected tool (Axis A)
        seen_tools = {s.expected_tool for s in self.contract.seeds if s.expected_tool}
        for tname in sorted(seen_tools):
            cid = f"auto_omission::{tname}"
            self.cells[cid] = CoverageCellStats(cell_id=cid, surface="prose")

        # 3. Non-prose serving & context surfaces (Axis B)
        for trap in ("null_field", "extreme_int", "empty_list", "deep_nest"):
            cid = f"tool_return::{trap}"
            self.cells[cid] = CoverageCellStats(cell_id=cid, surface="tool_return")

        self.cells["cache_state::warm_prefix"] = CoverageCellStats(
            cell_id="cache_state::warm_prefix", surface="cache_state"
        )
        self.cells["budget_pressure::tight_max_tokens"] = CoverageCellStats(
            cell_id="budget_pressure::tight_max_tokens", surface="budget_pressure"
        )
        self.cells["legacy_prompt::cot_extraction"] = CoverageCellStats(
            cell_id="legacy_prompt::cot_extraction", surface="legacy_prompt"
        )

    def select_next_cell(self) -> CoverageCellStats:
        """Surface-stratified AFL priority: interleave uncovered surfaces first, then boundaries."""
        uncovered = [c for c in self.cells.values() if c.executions == 0]
        if uncovered:
            # Pick from the surface with the fewest total executions so no surface is starved
            surface_execs: dict[str, int] = {}
            for c in self.cells.values():
                surface_execs[c.surface] = surface_execs.get(c.surface, 0) + c.executions
            return min(uncovered, key=lambda c: (surface_execs.get(c.surface, 0), c.cell_id))

        # Score = lower executions + bonus for cells with active stage-1 hits not yet exhausted
        def priority_key(c: CoverageCellStats) -> tuple[float, int, str]:
            boundary_bonus = 2.0 if (c.stage1_hits > 0 and c.confirmed_bugs == 0) else 0.0
            score = (c.executions + 1.0) / (1.0 + boundary_bonus)
            return (score, c.executions, c.cell_id)

        return min(self.cells.values(), key=priority_key)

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
