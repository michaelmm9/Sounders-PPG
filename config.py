"""Project-wide settings. Every threshold lives here with the reason it was chosen."""

from pathlib import Path

# --- Scope -------------------------------------------------------------------
SEASON: int = 2026
# Phase 6 (decided 2026-12-20): the seasons the pipeline ingests and models. Results are
# compared within a season, never across (see CLAUDE.md, Scope). SEASON above stays the
# single season of the v1.0 analysis until the marts and analysis code are season-aware.
SEASONS: tuple[int, ...] = (2024, 2025, 2026)
# Used only if the sources have not fully processed SEASON. Switching is a manual
# decision (change SEASON and note it in the README), never an automatic fallback,
# so results can't silently describe the wrong year.
FALLBACK_SEASON: int = 2025
TEAM_NAME: str = "Seattle Sounders FC"
LEAGUE: str = "mls"
# MLS regular-season matches per team, every season; used as a completeness check.
EXPECTED_MATCHES: int = 34
# Official final standings per season, from OUTSIDE our sources, so the tests can catch
# an error in ASA or in our own SQL. A season in SEASONS without an entry here fails
# the standings test until it is researched.
# 2024: 4th in the West, 16W 9D 9L. Sources (checked 2026-12-20): FBref club history
#   (https://aws.fbref.com/en/squads/6218ebd4/history/Seattle-Sounders-FC-Stats-and-History)
#   and the club's Decision Day recap (league's best defence, 35 GA).
# 2025: 5th in the West, 15W 10D 9L. Sources (checked 2026-12-20): club season-end recap
#   (55 points), Sounder at Heart (58 goals). Goals against is INDIRECT: Spotrac says 13
#   more than 2024 (35 + 13 = 48); no standings table was readable.
# 2026: 8th in the West, 12W 10D 12L. Sources (checked 2026-12-02):
#   https://en.wikipedia.org/wiki/2026_Seattle_Sounders_FC_season
#   https://www.squawka.com/us/mls-standings-2026/
OFFICIAL_STANDINGS: dict[int, dict[str, int]] = {
    2024: {"points": 57, "goals_for": 51, "goals_against": 35},
    2025: {"points": 55, "goals_for": 58, "goals_against": 48},
    2026: {"points": 46, "goals_for": 44, "goals_against": 46},
}

# --- "Played" definitions ----------------------------------------------------
# Primary: starting is the manager's choice before kickoff, so it cannot be affected
# by how the match goes. Substitutions can (e.g. attackers sent on when losing).
PRIMARY_PLAYED_DEFINITION: str = "started"
# "any_minutes" (any appearance > 0 minutes) was dropped on 2026-12-03: a short sub
# appearance is mostly decided by the score at the time (attackers on when losing, a
# defender on to protect a lead), so it measures game state more than the player.
PLAYED_DEFINITIONS: tuple[str, ...] = ("started", "min_45")
# Roughly one half: a substantial share of the match. Applied to FBref minutes (capped
# at 90), so 45 means half of a 90-minute match; ASA minutes include stoppage time.
MIN_MINUTES_THRESHOLD: int = 45

# --- Replacement level -------------------------------------------------------
# Top N players by minutes at each position are "regulars"; the rest are replacement
# level. The counts sum to 11 and mirror Seattle's actual starting shape: a 4-2-3-1 in
# 30 of 34 matches (checked in marts.fact_appearance). AM maps to MID (see
# data/manual/position_groups.csv), so the "2" and the "3" are both MID: 5 MID, 1 FWD.
# (Originally 4-4-2-style MID 4 / FWD 2, which made a regular AM starter count as
# replacement level and left the FWD replacement pool almost empty.)
REGULARS_PER_POSITION: dict[str, int] = {"GK": 1, "DEF": 4, "MID": 5, "FWD": 1}
# Same idea for the fine-group sensitivity run (position_group_fine): 1+2+2+2+3+1 = 11.
# DF and MF are not listed: they hold only players who never started (broad sub codes),
# who are replacement level by definition. Phase 4 assigns them to a fine pool.
REGULARS_PER_POSITION_FINE: dict[str, int] = {
    "GK": 1, "CB": 2, "FB": 2, "DM-CM": 2, "AM-wide": 3, "ST": 1,
}
# Sensitivity runs shift each count by this much in both directions. GK and FWD at -1
# would leave zero regulars, so the analysis must keep every count at 1 or more.
REGULARS_SENSITIVITY_STEP: int = 1
# Per-match ranking only (sensitivity run): a player needs at least this many eligible
# matches to be a regular. Without it, Edson Carli (1 eligible match, 63 minutes) ranked
# 3rd in MID at 63 min/match. 10 keeps Joveljic (14) and drops short call-ups
# (Carli 1, Minoungou 5, Sandnes/Gaffney/Jauregui 2).
MIN_ELIGIBLE_FOR_PER_MATCH: int = 10
# Fine-split pools for players who never started (FBref gives them only a broad DF/MF
# code): use their most common ASA general_position instead (agreed 2026-12-02;
# gives Gaffney FB, Sandnes CB, Jauregui FB). DM and CM pool together, as do AM and W,
# matching data/manual/position_groups.csv.
ASA_TO_FINE_GROUP: dict[str, str] = {
    "GK": "GK", "CB": "CB", "FB": "FB", "DM": "DM-CM", "CM": "DM-CM",
    "AM": "AM-wide", "W": "AM-wide", "ST": "ST",
}
# FBref's broad substitute codes that have no fine group of their own.
BROAD_FINE_CODES: tuple[str, ...] = ("DF", "MF")
# A replacement pool needs at least this many appearances (under the run's "played"
# definition) to give a replacement PPG; smaller pools give NaN ("not estimable").
# Decided 2026-12-05: in the fine split the FB pool was a single start (Baker, a win),
# so replacement PPG = 3.00 and both regular full-backs came out near -1.7.
MIN_REPLACEMENT_POOL: int = 10

# --- Uncertainty -------------------------------------------------------------
N_BOOTSTRAP: int = 2_000
INTERVAL_LEVEL: float = 0.90
# Fixed so that re-running the analysis reproduces the same intervals.
RANDOM_SEED: int = 2026
# Players with fewer matches than this on either side (played/missed) are flagged.
SMALL_SAMPLE_THRESHOLD: int = 5

# --- Paths -------------------------------------------------------------------
# Anchored to this file so scripts work from any working directory.
PROJECT_ROOT: Path = Path(__file__).resolve().parent
DATA_DIR: Path = PROJECT_ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"
RAW_ASA_DIR: Path = RAW_DIR / "asa"
RAW_FBREF_DIR: Path = RAW_DIR / "fbref"
MANUAL_DIR: Path = DATA_DIR / "manual"
WAREHOUSE_PATH: Path = DATA_DIR / "warehouse.duckdb"
SQL_DIR: Path = PROJECT_ROOT / "src" / "sql"
FIGURES_DIR: Path = PROJECT_ROOT / "outputs" / "figures"
TABLES_DIR: Path = PROJECT_ROOT / "outputs" / "tables"



def season_dir(base: Path, season: int) -> Path:
    """Folder for one season's raw files, e.g. data/raw/asa/season=2026.

    The "season=2026" form is hive partitioning: DuckDB reads the folder name back as
    a `season` column, so no ingest code has to add one.
    """
    return base / f"season={season}"


# ASA's API can be slow (2026-12-20: 19 s for the team list); the client's default
# 30 s timeout then fails on season-sized queries.
ASA_REQUEST_TIMEOUT: int = 120

FBREF_LEAGUE: str ="USA-Major League Soccer"   # key in soccerdata/config/league_dict.json
FBREF_TEAM_NAME: str = "Seattle Sounders"        # FBref's spelling differs from ASA's
SOCCERDATA_DIR: Path = PROJECT_ROOT / "soccerdata"