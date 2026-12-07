"""Match-level bootstrap for the metrics in analysis/metrics.py.

Each resample draws the season's matches with replacement (a match drawn twice brings
all its grid rows twice) and recomputes every metric, including the replacement pool,
on that simulated season. Regulars stay fixed: they define the comparison, they aren't
an estimate. The interval is the percentile range across resamples.

Why matches and not players or rows: a match is the unit that produces the result, and
all players in it share that result.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from analysis.metrics import results_for
from config import INTERVAL_LEVEL, N_BOOTSTRAP, RANDOM_SEED

# Metric columns carried from each resample into the summary.
BOOT_METRICS: tuple[str, ...] = ("PPG_diff", "ppg_above_repl")


def bootstrap(
    grid: pd.DataFrame,
    match_ids: np.ndarray,
    regulars: pd.DataFrame,
    definition: str = "started",
    n_boot: int = N_BOOTSTRAP,
    seed: int = RANDOM_SEED,
    **results_kwargs,
) -> pd.DataFrame:
    """Resample matches n_boot times; return one row per player per resample.

    match_ids must be in a fixed order (load_matches sorts by match_number) so the same
    seed always gives the same draws. Extra keyword arguments (group_col, outcome,
    min_pool) are passed to results_for.
    """
    rng = np.random.default_rng(seed)
    runs = []
    for b in range(n_boot):
        sample = rng.choice(match_ids, size=len(match_ids), replace=True)
        g = pd.DataFrame({"match_id": sample}).merge(grid, on="match_id", how="left")
        t = results_for(g, regulars, definition, **results_kwargs)
        t = t[["player_id", *BOOT_METRICS]]
        t["resample"] = b
        runs.append(t)
    return pd.concat(runs, ignore_index=True)


def summarize_bootstrap(
    boot: pd.DataFrame, n_boot: int = N_BOOTSTRAP, level: float = INTERVAL_LEVEL
) -> pd.DataFrame:
    """Percentile interval and valid share per player for each metric in BOOT_METRICS.

    NaN resamples (e.g. none of his absences drawn) are skipped by quantile but counted
    in *_valid, the share of resamples that produced a number. A player missing from a
    resample entirely (none of his eligible matches drawn) also counts as not valid.
    """
    lo, hi = (1 - level) / 2, 1 - (1 - level) / 2
    grouped = boot.groupby("player_id")
    parts = {}
    for metric in BOOT_METRICS:
        parts[f"{metric}_lo"] = grouped[metric].quantile(lo)
        parts[f"{metric}_hi"] = grouped[metric].quantile(hi)
        parts[f"{metric}_valid"] = grouped[metric].count() / n_boot
    return pd.DataFrame(parts).reset_index()
