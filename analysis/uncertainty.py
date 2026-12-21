"""Match-level bootstrap for the metrics in analysis/metrics.py.

Each resample draws the season's matches with replacement (a match drawn twice brings
all its grid rows twice) and recomputes every metric, including the replacement pool,
on that simulated season. Regulars stay fixed: they define the comparison, they aren't
an estimate. The interval is the percentile range across resamples.

Why matches and not players or rows: a match is the unit that produces the result, and
all players in it share that result.

Seasons (Phase 6): bootstrap_by_season resamples matches *within* each season (34 from
2024, 34 from 2025, ...), never across, the same rule as the point estimates.
pool_bootstrap then pools every resample with the real seasons' fixed weights.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from analysis.metrics import pick_regulars, results_for, weighted_pool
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


def bootstrap_by_season(
    grid: pd.DataFrame,
    matches: pd.DataFrame,
    definition: str = "started",
    n_boot: int = N_BOOTSTRAP,
    seed: int = RANDOM_SEED,
    group_col: str = "position_group",
    regulars_kwargs: dict | None = None,
    **results_kwargs,
) -> pd.DataFrame:
    """bootstrap() once per season; one row per player per season per resample.

    Each season gets its own seed (seed + season). With one shared seed, resample b
    would draw the same match positions in every season, tying the seasons' draws
    together for no reason. Regulars are each season's own, fixed as in bootstrap().
    """
    runs = []
    for season, g in grid.groupby("season"):
        ids = matches.loc[matches["season"] == season, "match_id"].to_numpy()
        regulars = pick_regulars(g, group_col=group_col, **(regulars_kwargs or {}))
        b = bootstrap(
            g, ids, regulars, definition, n_boot=n_boot, seed=seed + season,
            group_col=group_col, **results_kwargs,
        )
        b["season"] = season
        runs.append(b)
    return pd.concat(runs, ignore_index=True)


def pool_bootstrap(boot: pd.DataFrame, by_season: pd.DataFrame) -> pd.DataFrame:
    """Pool each resample across seasons; one row per player per resample.

    The weights are FIXED at the real seasons' values (from results_by_season), the same
    way regulars are fixed: they are part of how the estimate is defined, not something
    being estimated. Only the per-season metrics vary between resamples.
    The result has the same columns as bootstrap(), so summarize_bootstrap works on it.
    """
    weights = by_season[["player_id", "season", "w_onoff", "w_repl"]]
    b = boot.merge(weights, on=["player_id", "season"], how="left", validate="many_to_one")
    return weighted_pool(b, ["player_id", "resample"])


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


def attach_intervals(
    table: pd.DataFrame, boot: pd.DataFrame, n_boot: int = N_BOOTSTRAP
) -> pd.DataFrame:
    """Merge summarize_bootstrap's intervals onto a table of point estimates.

    An interval is blanked wherever its point estimate is NaN. Otherwise a few lucky
    resamples can produce one: in the pooled run the GK replacement pool reaches 10
    starts in only ~29% of resamples, and that gave Andrew Thomas an interval of
    [0.00, 0.00] (he is in his own pool) for a metric with no estimate.
    """
    out = table.merge(summarize_bootstrap(boot, n_boot), on="player_id", how="left")
    for metric in BOOT_METRICS:
        no_estimate = out[metric].isna()
        out.loc[no_estimate, [f"{metric}_lo", f"{metric}_hi"]] = np.nan
    return out
