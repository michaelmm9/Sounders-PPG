"""Project-wide settings. Every threshold lives here with the reason it was chosen."""

from pathlib import Path

# --- Scope -------------------------------------------------------------------
SEASON: int = 2026
# Used only if the sources have not fully processed SEASON. Switching is a manual
# decision (change SEASON and note it in the README), never an automatic fallback,
# so results can't silently describe the wrong year.
FALLBACK_SEASON: int = 2025
TEAM_NAME: str = "Seattle Sounders FC"
LEAGUE: str = "mls"
# MLS regular-season matches per team; used as a completeness check.
EXPECTED_MATCHES: int = 34
# Official 2026 final standings, from OUTSIDE our sources, so the tests can catch an
# error in ASA or in our own SQL. 8th in the West, 12W 10D 12L.
# Sources (checked 2026-12-02): https://en.wikipedia.org/wiki/2026_Seattle_Sounders_FC_season
# and https://www.squawka.com/us/mls-standings-2026/
OFFICIAL_SEASON_POINTS: int = 46
OFFICIAL_GOALS_FOR: int = 44
OFFICIAL_GOALS_AGAINST: int = 46

# --- "Played" definitions ----------------------------------------------------
# Primary: starting is the manager's choice before kickoff, so it cannot be affected
# by how the match goes. Substitutions can (e.g. attackers sent on when losing).
PRIMARY_PLAYED_DEFINITION: str = "started"
PLAYED_DEFINITIONS: tuple[str, ...] = ("started", "any_minutes", "min_45")
# Roughly one half: a substantial share of the match.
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

FBREF_LEAGUE: str = "USA-Major League Soccer"   # key in soccerdata/config/league_dict.json
FBREF_TEAM_NAME: str = "Seattle Sounders"        # FBref's spelling differs from ASA's
SOCCERDATA_DIR: Path = PROJECT_ROOT / "soccerdata"