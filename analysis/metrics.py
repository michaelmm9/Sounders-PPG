"""Player metrics: on/off difference and value above replacement level.

Moved here from analysis/notebooks/04_analysis.ipynb once the exploration settled.
Everything works on the *eligibility grid*: one row per player per match inside his
roster stint, whether he played or not (see build_grid). "Did not play" rows are never
stored in the warehouse; they appear here as grid rows with no appearance.

Typical use:
    con = duckdb.connect(str(WAREHOUSE_PATH), read_only=True)
    grid = build_grid(con)
    regulars = pick_regulars(grid)
    table = results_for(grid, regulars, "started")
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from config import (
    ASA_TO_FINE_GROUP,
    BROAD_FINE_CODES,
    MIN_ELIGIBLE_FOR_PER_MATCH,
    MIN_MINUTES_THRESHOLD,
    MIN_REPLACEMENT_POOL,
    REGULARS_PER_POSITION,
    SMALL_SAMPLE_THRESHOLD,
)

# --- Loading -----------------------------------------------------------------

# One row per player per eligible match. A match is eligible when its date falls inside
# the player's roster stint (BETWEEN works because stint dates are never NULL). The
# appearance columns are NULL when he didn't play. Ordered so results are reproducible.
GRID_SQL = """
    SELECT
        s.player_id, s.start_date, s.end_date, s.stint_type,
        m.match_id, m.match_date, m.match_number, m.home_away, m.opponent,
        m.goals_for, m.goals_against, m.goal_diff, m.result, m.team_points,
        a.started, a.minutes, a.minutes_fbref, a.position_played,
        p.player_name, p.position_group, p.position_group_fine
    FROM marts.player_roster_stint AS s
    JOIN marts.dim_match AS m
      ON m.match_date BETWEEN s.start_date AND s.end_date
    LEFT JOIN marts.fact_appearance AS a
      ON a.player_id = s.player_id AND a.match_id = m.match_id
    LEFT JOIN marts.dim_player AS p
      ON p.player_id = s.player_id
    ORDER BY s.player_id, m.match_number
"""

# Each player's most common ASA position, for the fine-split fallback.
ASA_POSITION_SQL = """
    SELECT player_id, mode(general_position) AS asa_position
    FROM staging.stg_asa_player_games
    GROUP BY player_id
"""


def build_grid(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Return the eligibility grid, with position_group_fine already remapped.

    Players who never started carry a broad DF/MF code in position_group_fine; they are
    moved to the fine pool of their ASA general_position (see config.ASA_TO_FINE_GROUP).
    """
    grid = con.sql(GRID_SQL).df()
    asa = con.sql(ASA_POSITION_SQL).df()

    fallback = grid["player_id"].map(
        asa.set_index("player_id")["asa_position"].map(ASA_TO_FINE_GROUP)
    )
    is_broad = grid["position_group_fine"].isin(BROAD_FINE_CODES)
    grid.loc[is_broad, "position_group_fine"] = fallback[is_broad]
    return grid


def load_matches(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Return dim_match in match order (the bootstrap draws from this order)."""
    return con.sql("SELECT * FROM marts.dim_match ORDER BY match_number").df()


# --- "Played" ----------------------------------------------------------------


def played_flag(grid: pd.DataFrame, definition: str) -> pd.Series:
    """True/False per grid row: did the player 'play' this match, under this definition?

    "started" (primary): started the match.
    "min_45" (sensitivity): at least MIN_MINUTES_THRESHOLD FBref minutes (capped at 90,
    so 45 means half of a 90-minute match).
    """
    if definition == "started":
        return grid["started"].fillna(False).astype(bool)
    if definition == "min_45":
        return grid["minutes_fbref"].fillna(0) >= MIN_MINUTES_THRESHOLD
    raise ValueError(f"Unknown played definition: {definition}")


# --- Regulars ----------------------------------------------------------------


def pick_regulars(
    grid: pd.DataFrame,
    group_col: str = "position_group",
    counts: dict[str, int] = REGULARS_PER_POSITION,
    rank_by: str = "total",
    min_eligible: int = MIN_ELIGIBLE_FOR_PER_MATCH,
) -> pd.DataFrame:
    """Label each player regular / replacement within his position group.

    The top counts[group] players by minutes are regulars; everyone else is
    replacement level. rank_by="total" ranks on total minutes (primary);
    rank_by="per_match" ranks on minutes per eligible match (fairer to mid-season
    signings), and players with fewer than min_eligible eligible matches can't be
    regulars under it.
    """
    # Minutes are NaN for matches he didn't play; sum skips them.
    table = (
        grid.groupby(["player_id", "player_name", group_col])
        .agg(total_minutes=("minutes", "sum"), n_eligible=("match_id", "size"))
        .reset_index()
    )
    table["minutes_per_match"] = table["total_minutes"] / table["n_eligible"]

    # A dict, so a misspelled rank_by raises a KeyError instead of ranking on the wrong thing.
    rank_col = {"total": "total_minutes", "per_match": "minutes_per_match"}[rank_by]
    table["rank_value"] = table[rank_col]
    if rank_by == "per_match":
        # Too few eligible matches: no rank value, so they sort to the bottom of the group.
        table.loc[table["n_eligible"] < min_eligible, "rank_value"] = np.nan

    table["rank"] = table.groupby(group_col)["rank_value"].rank(
        ascending=False, method="first", na_option="bottom"
    )
    # Groups not in counts get 0 regular spots.
    table["n_regulars"] = table[group_col].map(counts).fillna(0)
    table["is_regular"] = table["rank"] <= table["n_regulars"]
    return table


def shift_counts(counts: dict[str, int], step: int) -> dict[str, int]:
    """Add step to every position's regular count, never going below 1."""
    return {pos: max(1, n + step) for pos, n in counts.items()}


# --- Metrics -----------------------------------------------------------------


def results_for(
    grid: pd.DataFrame,
    regulars: pd.DataFrame,
    definition: str,
    group_col: str = "position_group",
    min_pool: int = MIN_REPLACEMENT_POOL,
    outcome: str = "team_points",
) -> pd.DataFrame:
    """One row per player: counts, on/off and above-replacement values for one setup.

    outcome="team_points" gives points per game (primary); outcome="goal_diff" gives
    goal difference per game (secondary). Column names keep their PPG_* names either
    way; the "outcome" column records which was used.

    The replacement pool is every appearance (under this run's "played" definition) by a
    replacement-level player in the same pool, pooled by appearance. A pool with fewer
    than min_pool appearances gives NaN ("not estimable"). The *_loo columns repeat the
    calculation with the player's own appearances removed from his pool.
    """
    g = grid.copy()
    g["played"] = played_flag(g, definition)

    # Regular label AND pool come from the regulars table, renamed to "pool_group" so
    # they never clash with grid's own position columns.
    pools = regulars[["player_id", "is_regular", group_col]].rename(
        columns={group_col: "pool_group"}
    )
    g = g.merge(pools, on="player_id", how="left", validate="many_to_one")

    # Counts per player.
    table = (
        g.groupby(["player_id", "player_name", "pool_group"])
        .agg(n_eligible=("played", "size"), n_played=("played", "sum"))
        .reset_index()
    )
    table["n_missed"] = table["n_eligible"] - table["n_played"]

    # On/off (doesn't depend on regulars at all).
    table["PPG_in"] = table["player_id"].map(g[g["played"]].groupby("player_id")[outcome].mean())
    table["PPG_out"] = table["player_id"].map(g[~g["played"]].groupby("player_id")[outcome].mean())
    table["PPG_diff"] = table["PPG_in"] - table["PPG_out"]

    # Replacement level per pool.
    repl_rows = g[g["played"] & (g["is_regular"] == False)]  # noqa: E712 (NaN-safe)
    repl_stats = repl_rows.groupby("pool_group")[outcome].agg(["mean", "count", "sum"])
    pool_n = table["pool_group"].map(repl_stats["count"]).fillna(0)
    pool_sum = table["pool_group"].map(repl_stats["sum"]).fillna(0)

    table["repl_n"] = pool_n.astype(int)
    table["repl_ppg"] = table["pool_group"].map(repl_stats["mean"]).where(pool_n >= min_pool)
    table["ppg_above_repl"] = table["PPG_in"] - table["repl_ppg"]

    # Leave-one-out: pool totals minus his own contribution (0 for regulars).
    own = repl_rows.groupby("player_id")[outcome].agg(["sum", "count"])
    loo_n = pool_n - table["player_id"].map(own["count"]).fillna(0)
    loo_sum = pool_sum - table["player_id"].map(own["sum"]).fillna(0)
    table["repl_n_loo"] = loo_n.astype(int)
    table["repl_ppg_loo"] = (loo_sum / loo_n).where(loo_n >= min_pool)
    table["ppg_above_repl_loo"] = table["PPG_in"] - table["repl_ppg_loo"]

    table["flag"] = (table["n_played"] < SMALL_SAMPLE_THRESHOLD) | (
        table["n_missed"] < SMALL_SAMPLE_THRESHOLD
    )
    table["definition"] = definition
    table["outcome"] = outcome
    return table.rename(columns={"pool_group": group_col})


# --- Diagnostics -------------------------------------------------------------


def venue_adjusted_onoff(
    grid: pd.DataFrame, definition: str = "started", outcome: str = "team_points"
) -> pd.DataFrame:
    """On/off within home matches and within away matches, and their average.

    Comparing home with home and away with away removes venue as a reason for a gap.
    The average is NaN when a player has no data on one side at one venue.
    """
    g = grid.assign(played=played_flag(grid, definition))
    cells = g.groupby(["player_name", "home_away", "played"])[outcome].mean().unstack(
        ["home_away", "played"]
    )
    out = pd.DataFrame(
        {
            "onoff_home": cells[("H", True)] - cells[("H", False)],
            "onoff_away": cells[("A", True)] - cells[("A", False)],
        }
    )
    out["onoff_venue_adj"] = out[["onoff_home", "onoff_away"]].mean(axis=1, skipna=False)
    return out


def absence_home_share(grid: pd.DataFrame, definition: str = "started") -> pd.DataFrame:
    """Per player: matches missed, how many at home, and the home share."""
    g = grid.assign(played=played_flag(grid, definition))
    out = (
        g[~g["played"]]
        .groupby("player_name")
        .agg(
            n_missed=("home_away", "size"),
            n_missed_home=("home_away", lambda s: (s == "H").sum()),
        )
    )
    out["home_share"] = out["n_missed_home"] / out["n_missed"]
    return out


def co_absence(
    grid: pd.DataFrame, player_ids: list[str], definition: str = "started"
) -> dict[str, pd.DataFrame]:
    """Shared absences for every pair of the given players.

    Returns "count" (matches both missed; the diagonal is each player's own misses),
    "share" (share of the row player's absences the column player also missed) and
    "excess" (count minus what independent absences would give: n_a * n_b / n_matches).
    The players must share the same eligible matches (e.g. full-season regulars).
    """
    g = grid[grid["player_id"].isin(player_ids)].assign(played=played_flag(grid, definition))
    missed = (~g.pivot(index="match_id", columns="player_name", values="played")).astype(int)

    count = missed.T @ missed  # (a, b) = sum over matches of missed_a * missed_b
    own = np.diag(count)
    share = count.div(own, axis=0)
    expected = pd.DataFrame(np.outer(own, own) / len(missed), index=count.index, columns=count.columns)
    return {"count": count, "share": share, "excess": count - expected}
