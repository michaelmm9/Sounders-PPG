"""Pull the MLS schedule and Seattle's match lineups from FBref, one folder per season
(data/raw/fbref/season=2026/schedule.parquet and lineups.parquet).

Run from the project root:
    .\.venv\Scripts\python.exe -m src.ingest.fbref

The first run downloads one page per match and is slow on purpose: soccerdata waits
between requests so FBref doesn't block us. Pages are cached in soccerdata/data/, so
re-runs read from disk, take seconds, and produce identical files (idempotent).
"""

import os

import config

# Must happen BEFORE importing soccerdata: it reads SOCCERDATA_DIR once, at import
# time, to find our league_dict.json (where MLS is registered) and its cache folder.
os.environ["SOCCERDATA_DIR"] = str(config.SOCCERDATA_DIR)

import pandas as pd  # noqa: E402  (imports after code are intentional, see above)
import soccerdata as sd  # noqa: E402

from src.ingest.common import save_parquet  # noqa: E402


def make_reader(season: int) -> sd.FBref:
    """An FBref reader for MLS in the given season."""
    return sd.FBref(leagues=config.FBREF_LEAGUE, seasons=str(season))


def fetch_schedule(fbref: sd.FBref) -> pd.DataFrame:
    """Every MLS game in the season (all teams, regular season and playoffs).

    force_cache=True: league_dict.json says MLS seasons end in December, so soccerdata
    treats 2026 as "in progress" and would re-download the schedule on every call.
    Our games are finished (every season in config.SEASONS), so the cached copy is final. To force a fresh copy,
    delete soccerdata/data/FBref/schedule_*.html.
    """
    return fbref.read_schedule(force_cache=True).reset_index()


def team_game_ids(schedule: pd.DataFrame, team_name: str) -> list[str]:
    """FBref game_ids of the team's games that have a match report (i.e. were played)."""
    is_team = (schedule["home_team"] == team_name) | (schedule["away_team"] == team_name)
    has_report = schedule["match_report"].notna()  # lineups live on the match report page
    game_ids = schedule.loc[is_team & has_report, "game_id"].tolist()
    # Fewer than a full season means a wrong team name or an incomplete source:
    # fail loudly instead of quietly analysing part of a season.
    if len(game_ids) < config.EXPECTED_MATCHES:
        raise ValueError(
            f"Found {len(game_ids)} played games for {team_name!r}; "
            f"expected at least {config.EXPECTED_MATCHES}. Check FBREF_TEAM_NAME."
        )
    return game_ids


def fetch_lineups(fbref: sd.FBref, game_ids: list[str]) -> pd.DataFrame:
    """Matchday squads (starters + bench) for both teams in each game."""
    lineups = fbref.read_lineup(match_id=game_ids, force_cache=True).reset_index()

    # read_lineup skips games it can't parse instead of failing, so check that
    # every requested game came back.
    n_returned = lineups["game"].nunique()
    if n_returned != len(game_ids):
        raise ValueError(f"Asked for {len(game_ids)} games' lineups, got {n_returned}")

    # Format-only fixes (no information lost) so Parquet can store the columns:
    # - minutes: text from the page ("90") mixed with the number 0 that soccerdata
    #   fills in for unused subs. errors="raise" fails loudly on anything non-numeric.
    lineups["minutes_played"] = pd.to_numeric(
        lineups["minutes_played"], errors="raise"
    ).astype("Int64")  # "Int64" (capital I) = integer that allows missing values
    # - is_starter: True/False, possibly mixed with NaN; "boolean" allows missing values.
    lineups["is_starter"] = lineups["is_starter"].astype("boolean")
    return lineups


def main() -> None:
    for season in config.SEASONS:
        print(f"Season {season}")
        fbref = make_reader(season)

        schedule = fetch_schedule(fbref)
        game_ids = team_game_ids(schedule, config.FBREF_TEAM_NAME)
        print(f"  Fetching lineups for {len(game_ids)} games (slow on the first run)...")
        lineups = fetch_lineups(fbref, game_ids)

        # One folder per season (data/raw/fbref/season=2026/...), see config.season_dir.
        directory = config.season_dir(config.RAW_FBREF_DIR, season)
        for name, df in {"schedule": schedule, "lineups": lineups}.items():
            path = save_parquet(df, directory, name)
            print(f"  {name:<9} {len(df):>5} rows -> {path.relative_to(config.PROJECT_ROOT)}")


if __name__ == "__main__":
    main()