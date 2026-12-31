"""Cali: Hybrid differential auditing, cost-tier optimization & migration verification."""

from cali.wrap import TrajectoryRecorder, record_agent_loop, wrap

__version__ = "0.2.1"
__all__ = ["__version__", "TrajectoryRecorder", "record_agent_loop", "wrap"]
