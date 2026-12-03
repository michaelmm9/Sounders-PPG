"""Data quality tests for the DuckDB warehouse.

Run after `python -m src.load`, and before regenerating any analysis output:
    .\\.venv\\Scripts\\python.exe -m pytest -v

Pattern: most tests query for the rows that BREAK a rule and assert there are none.
A failure then prints the offending rows, not just "False".
"""

from collections.abc import Iterator

import duckdb
import pytest

import config


@pytest.fixture(scope="module")
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    """One read-only connection shared by every test in this file.

    read_only: tests can never change the data, and they can run while a notebook
    holds its own read-only connection.
    """
    if not config.WAREHOUSE_PATH.exists():
        pytest.fail(f"{config.WAREHOUSE_PATH} is missing. Run `python -m src.load` first.")
    connection = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    yield connection  # the tests run here
    connection.close()  # runs after the last test, even if one failed


def rows(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[tuple]:
    return con.execute(sql, params or []).fetchall()


def scalar(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None):
    return con.execute(sql, params or []).fetchone()[0]


# --- Structure -----------------------------------------------------------------

EXPECTED_OBJECTS = [
    ("staging", "stg_asa_games"),
    ("staging", "stg_asa_player_games"),
    ("staging", "stg_fbref_lineups"),
    ("staging", "stg_player_id_map"),
    ("staging", "stg_roster_stints"),
    ("marts", "dim_match"),
    ("marts", "dim_player"),
    ("marts", "fact_appearance"),
    ("marts", "player_roster_stint"),
]


# parametrize: pytest runs this test once per (schema, name) pair and reports each one
# separately, so a failure names the exact missing object.
@pytest.mark.parametrize(("schema", "name"), EXPECTED_OBJECTS)
def test_object_exists(con, schema: str, name: str) -> None:
    # Catches a .sql file saved in the wrong folder: load.py would just skip it.
    n = scalar(
        con,
        """
        SELECT count(*) FROM (
            SELECT schema_name, table_name AS name FROM duckdb_tables()
            UNION ALL
            SELECT schema_name, view_name FROM duckdb_views()
        )
        WHERE schema_name = ? AND name = ?
        """,
        [schema, name],
    )
    assert n == 1, f"{schema}.{name} does not exist"


# --- Matches -------------------------------------------------------------------

def test_match_count(con) -> None:
    n = scalar(con, "SELECT count(*) FROM marts.dim_match")
    assert n == config.EXPECTED_MATCHES


def test_match_ids_unique(con) -> None:
    dupes = rows(con, "SELECT match_id FROM marts.dim_match GROUP BY 1 HAVING count(*) > 1")
    assert dupes == []


def test_team_points_valid_and_consistent(con) -> None:
    bad = rows(
        con,
        """
        SELECT match_id, goals_for, goals_against, result, team_points
        FROM marts.dim_match
        WHERE team_points NOT IN (0, 1, 3)
           OR team_points IS NULL
           OR (goals_for >  goals_against AND (team_points <> 3 OR result <> 'W'))
           OR (goals_for =  goals_against AND (team_points <> 1 OR result <> 'D'))
           OR (goals_for <  goals_against AND (team_points <> 0 OR result <> 'L'))
        """,
    )
    assert bad == [], f"Invalid or inconsistent points: {bad}"


def test_season_totals_match_official_standings(con) -> None:
    points, gf, ga = rows(
        con, "SELECT sum(team_points), sum(goals_for), sum(goals_against) FROM marts.dim_match"
    )[0]
    assert points == config.OFFICIAL_SEASON_POINTS
    assert gf == config.OFFICIAL_GOALS_FOR
    assert ga == config.OFFICIAL_GOALS_AGAINST


# --- Appearances ---------------------------------------------------------------

def test_eleven_starters_per_match(con) -> None:
    bad = rows(
        con,
        """
        SELECT d.match_id, count(f.match_id) FILTER (WHERE f.started) AS starters
        FROM marts.dim_match AS d
        LEFT JOIN marts.fact_appearance AS f ON f.match_id = d.match_id
        GROUP BY d.match_id
        HAVING starters <> 11
        """,
    )
    # LEFT JOIN from dim_match: a match with NO appearances shows up with 0 starters
    # instead of disappearing from the check.
    assert bad == [], f"Matches without 11 starters: {bad}"


def test_one_row_per_player_per_match(con) -> None:
    dupes = rows(
        con,
        "SELECT player_id, match_id FROM marts.fact_appearance GROUP BY ALL HAVING count(*) > 1",
    )
    assert dupes == []


def test_minutes_in_range(con) -> None:
    # Appearances only, so > 0. ASA includes stoppage time (max seen: 112).
    bad = rows(
        con,
        "SELECT player_id, match_id, minutes FROM marts.fact_appearance "
        "WHERE minutes IS NULL OR minutes <= 0 OR minutes > 130",
    )
    assert bad == [], f"Minutes out of range: {bad}"


def test_no_null_appearance_fields(con) -> None:
    # started/position_played come from a LEFT JOIN to FBref: NULL means that join failed.
    bad = rows(
        con,
        "SELECT player_id, match_id FROM marts.fact_appearance "
        "WHERE started IS NULL OR position_played IS NULL",
    )
    assert bad == [], f"Appearances missing FBref fields: {bad}"


def test_appearance_players_in_dim_player(con) -> None:
    missing = rows(
        con,
        "SELECT DISTINCT player_id FROM marts.fact_appearance "
        "ANTI JOIN marts.dim_player USING (player_id)",
    )
    assert missing == [], f"player_ids not in dim_player: {missing}"


def test_appearance_matches_in_dim_match(con) -> None:
    missing = rows(
        con,
        "SELECT DISTINCT match_id FROM marts.fact_appearance "
        "ANTI JOIN marts.dim_match USING (match_id)",
    )
    assert missing == []


def test_sources_agree_on_players_per_match(con) -> None:
    # ASA appearances vs FBref players with minutes, per match. If the two sources
    # disagree on who played, one of them (or our join) is wrong.
    bad = rows(
        con,
        """
        WITH asa AS (
            SELECT game_id, count(*) AS n FROM staging.stg_asa_player_games GROUP BY 1
        ),
        fbref AS (
            SELECT game_id, count(*) FILTER (WHERE minutes_played > 0) AS n
            FROM staging.stg_fbref_lineups GROUP BY 1
        )
        SELECT game_id, asa.n AS asa_n, fbref.n AS fbref_n
        FROM asa FULL OUTER JOIN fbref USING (game_id)
        WHERE asa.n IS DISTINCT FROM fbref.n
        """,
    )
    assert bad == [], f"ASA and FBref disagree: {bad}"


# --- Players -------------------------------------------------------------------

def test_id_map_is_one_to_one(con) -> None:
    n, n_unique_fbref, n_null = rows(
        con,
        "SELECT count(*), count(DISTINCT fbref_player_name), "
        "count(*) FILTER (WHERE fbref_player_name IS NULL) FROM staging.stg_player_id_map",
    )[0]
    assert n_null == 0, "ASA players without an FBref match"
    assert n_unique_fbref == n, "an FBref name is mapped to more than one ASA player"


def test_player_overrides_all_used(con) -> None:
    # An override row whose ASA id matches no player is a typo or a stale row.
    unused = rows(
        con,
        "SELECT asa_player_id FROM raw.manual_player_id_overrides "
        "ANTI JOIN staging.stg_player_id_map ON asa_player_id = player_id",
    )
    assert unused == []


def test_dim_player_positions_complete(con) -> None:
    bad = rows(
        con,
        "SELECT player_id, player_name, primary_position FROM marts.dim_player "
        "WHERE primary_position IS NULL OR position_group IS NULL OR position_group_fine IS NULL",
    )
    assert bad == [], f"Players without a position group: {bad}"


def test_position_groups_match_config(con) -> None:
    # Every group used in dim_player must have a regulars count in config.
    groups = {g for (g,) in rows(con, "SELECT DISTINCT position_group FROM marts.dim_player")}
    assert groups <= set(config.REGULARS_PER_POSITION), groups - set(config.REGULARS_PER_POSITION)


def test_all_fbref_positions_mapped(con) -> None:
    # Catches FBref introducing a new position code (e.g. LW).
    unmapped = rows(
        con,
        """
        SELECT DISTINCT l.primary_position
        FROM staging.stg_fbref_lineups AS l
        ANTI JOIN raw.manual_position_groups AS p ON l.primary_position = p.fbref_position
        WHERE l.primary_position IS NOT NULL
        """,
    )
    assert unmapped == [], f"Position codes missing from position_groups.csv: {unmapped}"


# --- Roster stints -------------------------------------------------------------

def test_every_player_has_one_stint(con) -> None:
    bad = rows(
        con,
        """
        SELECT p.player_id, count(r.player_id) AS n
        FROM marts.dim_player AS p
        LEFT JOIN marts.player_roster_stint AS r USING (player_id)
        GROUP BY p.player_id
        HAVING n <> 1
        """,
    )
    assert bad == []


def test_stint_dates_valid(con) -> None:
    bad = rows(
        con,
        "SELECT player_id, start_date, end_date FROM marts.player_roster_stint "
        "WHERE start_date IS NULL OR end_date IS NULL OR start_date > end_date",
    )
    assert bad == []


def test_no_appearance_outside_stint(con) -> None:
    bad = rows(
        con,
        """
        SELECT f.player_id, d.match_date, r.start_date, r.end_date
        FROM marts.fact_appearance AS f
        JOIN marts.dim_match AS d USING (match_id)
        JOIN marts.player_roster_stint AS r USING (player_id)
        WHERE d.match_date NOT BETWEEN r.start_date AND r.end_date
        """,
    )
    assert bad == [], f"Appearances outside the roster stint: {bad}"


def test_roster_stints_csv_all_used(con) -> None:
    unused = rows(
        con,
        "SELECT asa_player_id, player_name FROM raw.manual_roster_stints "
        "ANTI JOIN staging.stg_player_id_map ON asa_player_id = player_id",
    )
    assert unused == [], f"roster_stints.csv rows matching no player: {unused}"


def test_no_unresearched_transfers(con) -> None:
    # A player on the full-season default whose matchday squads start after match 3 or
    # end before match 32 may be an unresearched transfer: add him to roster_stints.csv
    # (as joined / left / call_up, or full_season_checked).
    bad = rows(
        con,
        """
        WITH numbered AS (
            SELECT match_date, match_number FROM marts.dim_match
        ),
        squads AS (
            SELECT m.player_id, min(l.match_date) AS first_squad, max(l.match_date) AS last_squad
            FROM staging.stg_fbref_lineups AS l
            JOIN staging.stg_player_id_map AS m ON l.player_name = m.fbref_player_name
            GROUP BY 1
        )
        SELECT r.player_id, s.first_squad, s.last_squad
        FROM marts.player_roster_stint AS r
        JOIN squads AS s USING (player_id)
        WHERE r.stint_type = 'full_season_default'
          AND (s.first_squad > (SELECT match_date FROM numbered WHERE match_number = 3)
            OR s.last_squad  < (SELECT match_date FROM numbered WHERE match_number = 32))
        """,
    )
    assert bad == [], f"Possible unresearched transfers: {bad}"
