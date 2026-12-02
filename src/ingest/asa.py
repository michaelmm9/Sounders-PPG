"""Pull Seattle's games, player-game stats, teams and players from ASA into data/raw/asa/.

Run from the project root:
    .\.venv\Scripts\python.exe -m src.ingest.asa

Re-running replaces each file instead of appending, so it never duplicates data (idempotent).
No filtering happens here: raw files are an untouched copy of the source, and the
staging SQL decides what to keep (e.g. dropping the playoff game).
"""

from pathlib import Path
import pandas as pd
import numpy as np

from itscalledsoccer import AmericanSoccerAnalysis

import config
from src.ingest.common import save_parquet

def get_team_id(teams: pd.DataFrame, team_name: str) -> str:
    """Get ASA team_id for a given team_name"""
    matches = teams[teams['team_name'] == team_name]
    if len(matches) != 1:
        raise ValueError(f"Expected 1 match for team_name {team_name!r}, got {len(matches)}")
    return str(matches.iloc[0]['team_id'])

def fetch_games(asa: AmericanSoccerAnalysis, team_id: str, season: int) -> pd.DataFrame:
    """Fetch games for a given team_id in the season"""
    games = asa.get_games(
        leagues = config.LEAGUE, team_ids = team_id, season_name = str(season)
    )
    return games.to_pandas()

def fetch_player_games(
    asa: AmericanSoccerAnalysis, team_id: str, season: int
) -> pd.DataFrame:
    """One row per player per game the team played (minutes, position, xG stats)."""
    player_games = asa.get_player_xgoals(
        leagues=config.LEAGUE,
        team_ids=team_id,
        season_name=str(season),
        split_by_games=True,  # documented spelling: unknown kwargs are NOT checked
    )
    return player_games.to_pandas()


def _as_list_of_str(value) -> list[str]:
    """Normalize one season_name value to a list of strings.

    ASA returns a list for some players and a single value for others (depending on
    the league the record came from). Parquet needs one type per column.
    """
    # Check list-like first: pd.isna() on an array returns an array, not True/False.
    if isinstance(value, (list, tuple, np.ndarray)):
        return [str(v) for v in value]
    if pd.isna(value):
        return []
    return [str(value)]


def fetch_players(asa: AmericanSoccerAnalysis, player_ids: list[str]) -> pd.DataFrame:
    """Names and details for the given players; fail if any ID is unknown to ASA."""
    players = asa.get_players(leagues=config.LEAGUE, ids=player_ids).to_pandas()
    missing = set(player_ids) - set(players["player_id"])
    if missing:
        raise ValueError(f"ASA has no player record for IDs: {sorted(missing)}")
    # Storage-format fix only: every season is kept, just in one consistent shape.
    players["season_name"] = players["season_name"].map(_as_list_of_str)
    return players


def main() -> None:
    asa = AmericanSoccerAnalysis()

    teams = asa.get_teams(leagues=config.LEAGUE).to_pandas()
    team_id = get_team_id(teams, config.TEAM_NAME)

    games = fetch_games(asa, team_id, config.SEASON)
    player_games = fetch_player_games(asa, team_id, config.SEASON)

    # Guard against a season ASA hasn't processed yet. Switching to
    # FALLBACK_SEASON is a decision for a person (see config.py), not automatic.
    if games.empty or player_games.empty:
        raise RuntimeError(
            f"ASA returned no data for {config.TEAM_NAME} {config.SEASON}. "
            f"Consider config.FALLBACK_SEASON ({config.FALLBACK_SEASON})."
        )

    # Only the players who appeared for Seattle, not all of MLS.
    player_ids = sorted(player_games["player_id"].unique())
    players = fetch_players(asa, player_ids)

    tables = {
        "teams": teams,
        "games": games,
        "player_games": player_games,
        "players": players,
    }
    for name, df in tables.items():
        path = save_parquet(df, config.RAW_ASA_DIR, name)
        # Row counts are a quick sanity check: expect 35 games, ~552 player_games.
        print(f"{name:<13} {len(df):>5} rows -> {path.relative_to(config.PROJECT_ROOT)}")


if __name__ == "__main__":
    main()