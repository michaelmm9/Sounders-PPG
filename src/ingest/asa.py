"""Pull Seattle's games, player-game stats, game xG, teams and players from ASA.

Run from the project root:
    .\.venv\Scripts\python.exe -m src.ingest.asa

Layout (one folder per season, see config.season_dir):
    data/raw/asa/teams.parquet                     all MLS teams (not season-specific)
    data/raw/asa/players.parquet                   every player who played for Seattle
    data/raw/asa/season=2026/games.parquet         Seattle's games, incl. playoffs
    data/raw/asa/season=2026/player_games.parquet  one row per player per game
    data/raw/asa/season=2026/game_xgoals.parquet   one row per game: xG and xPoints

Re-running replaces each file instead of appending, so it never duplicates data (idempotent).
No filtering happens here: raw files are an untouched copy of the source, and the
staging SQL decides what to keep (e.g. dropping playoff games).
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


def fetch_game_xgoals(asa: AmericanSoccerAnalysis, game_ids: list[str]) -> pd.DataFrame:
    """One row per game: xG and expected points (xPoints) for home and away.

    get_game_xgoals has no team filter, so we ask for Seattle's game IDs. Fail if any
    game is missing or duplicated, since every game needs exactly one xG row.
    """
    xg = asa.get_game_xgoals(leagues=config.LEAGUE, game_ids=game_ids).to_pandas()
    if sorted(xg["game_id"]) != sorted(game_ids):
        missing = set(game_ids) - set(xg["game_id"])
        raise ValueError(
            f"Expected one xG row per game ({len(game_ids)}), got {len(xg)}. Missing: {sorted(missing)}"
        )
    return xg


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


def save_tables(tables: dict[str, pd.DataFrame], directory: Path) -> None:
    """Save each table as <directory>/<name>.parquet and print its row count."""
    for name, df in tables.items():
        path = save_parquet(df, directory, name)
        print(f"  {name:<13} {len(df):>5} rows -> {path.relative_to(config.PROJECT_ROOT)}")


def main() -> None:
    asa = AmericanSoccerAnalysis(request_timeout=config.ASA_REQUEST_TIMEOUT)

    teams = asa.get_teams(leagues=config.LEAGUE).to_pandas()
    team_id = get_team_id(teams, config.TEAM_NAME)

    all_player_ids: set[str] = set()
    for season in config.SEASONS:
        print(f"Season {season}")
        games = fetch_games(asa, team_id, season)
        player_games = fetch_player_games(asa, team_id, season)

        # Guard against a season ASA hasn't processed yet: fail rather than save an
        # empty season that would quietly drop out of the analysis.
        if games.empty or player_games.empty:
            raise RuntimeError(f"ASA returned no data for {config.TEAM_NAME} {season}.")

        game_xgoals = fetch_game_xgoals(asa, games["game_id"].tolist())

        # Rough check per season: 34 regular-season games plus any playoff games,
        # 13-17 players per game.
        save_tables(
            {"games": games, "player_games": player_games, "game_xgoals": game_xgoals},
            config.season_dir(config.RAW_ASA_DIR, season),
        )
        all_player_ids |= set(player_games["player_id"])

    # Only the players who appeared for Seattle (any season), not all of MLS. Player
    # records and teams don't change by season, so they are saved once, outside the
    # season folders.
    players = fetch_players(asa, sorted(all_player_ids))
    save_tables({"teams": teams, "players": players}, config.RAW_ASA_DIR)


if __name__ == "__main__":
    main()