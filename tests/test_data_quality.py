"""Data quality tests for the DuckDB warehouse.

Run after `python -m src.load`, and before regenerating any analysis output:
    .\\.venv\\Scripts\\python.exe -m pytest -v

Pattern: most tests query for the rows that BREAK a rule and assert there are none.
A failure then prints the offending rows, not just "False".

Seasons (Phase 6): rules that hold per season (34 matches, official standings, roster
research) are parametrized by season, so a failure names the season. Rules about single
rows (points consistent with the score, minutes in range) cover every season at once.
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
    return con.execute(sql, params or []).fetchall()[0][0]


# Use as a decorator: pytest runs the test once per season and reports each separately.
per_season = pytest.mark.parametrize("season", config.SEASONS)


# --- Structure -----------------------------------------------------------------

EXPECTED_OBJECTS = [
    ("staging", "stg_asa_games"),
    ("staging", "stg_asa_player_games"),
    ("staging", "stg_fbref_lineups"),
    ("staging", "stg_league_team_games"),
    ("staging", "stg_player_id_map"),
    ("staging", "stg_roster_stints"),
    ("staging", "stg_team_strength"),
    ("marts", "dim_match"),
    ("marts", "dim_player"),
    ("marts", "fact_appearance"),
    ("marts", "player_roster_stint"),
    ("marts", "player_season"),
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


def test_seasons_match_config(con) -> None:
    # Every configured season loaded, and nothing else.
    seasons = {s for (s,) in rows(con, "SELECT DISTINCT season FROM marts.dim_match")}
    assert seasons == set(config.SEASONS)


# --- Matches -------------------------------------------------------------------

@per_season
def test_match_count(con, season: int) -> None:
    n = scalar(con, "SELECT count(*) FROM marts.dim_match WHERE season = ?", [season])
    assert n == config.EXPECTED_MATCHES


@per_season
def test_match_numbers_are_1_to_34(con, season: int) -> None:
    numbers = [n for (n,) in rows(
        con, "SELECT match_number FROM marts.dim_match WHERE season = ? ORDER BY 1", [season]
    )]
    assert numbers == list(range(1, config.EXPECTED_MATCHES + 1))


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


def test_xpoints_present_and_valid(con) -> None:
    # Expected points per side lie between 0 and 3. Their sum is below 3 (a draw shares
    # points) but never below 2 (a draw gives 1 + 1).
    bad = rows(
        con,
        """
        SELECT match_id, xpoints_for, xpoints_against
        FROM marts.dim_match
        WHERE xpoints_for IS NULL OR xpoints_against IS NULL
           OR xpoints_for NOT BETWEEN 0 AND 3 OR xpoints_against NOT BETWEEN 0 AND 3
           OR xpoints_for + xpoints_against NOT BETWEEN 2 AND 3
        """,
    )
    assert bad == [], f"Missing or impossible xPoints: {bad}"


@per_season
def test_league_teams_play_34_games(con, season: int) -> None:
    # Every team in the league table has a full regular season, with xG for every game.
    bad = rows(
        con,
        """
        SELECT team_id, count(*) AS n_games, count(xg_for) AS n_with_xg
        FROM staging.stg_league_team_games
        WHERE season = ?
        GROUP BY team_id
        HAVING count(*) <> ? OR count(xg_for) <> count(*) OR count(xg_against) <> count(*)
        """,
        [season, config.EXPECTED_MATCHES],
    )
    assert bad == [], f"Teams without a full season of xG in {season}: {bad}"


@per_season
def test_league_xg_sums_balance(con, season: int) -> None:
    # Every chance one team creates is one its opponent concedes, so across the league
    # total xG for equals total xG against (before Seattle's games are left out).
    total_for, total_against = rows(
        con,
        "SELECT sum(xg_for), sum(xg_against) FROM staging.stg_league_team_games WHERE season = ?",
        [season],
    )[0]
    assert total_for == pytest.approx(total_against)


def test_league_table_agrees_with_seattle_games(con) -> None:
    # Seattle's rows in the league table must match dim_match (two separate ASA queries).
    bad = rows(
        con,
        """
        SELECT m.match_id, m.xgoals_for, l.xg_for, m.xgoals_against, l.xg_against
        FROM marts.dim_match AS m
        LEFT JOIN staging.stg_league_team_games AS l
               ON l.game_id = m.match_id
              AND l.team_id = (SELECT team_id FROM raw.asa_teams
                               WHERE team_name = 'Seattle Sounders FC')
        WHERE l.game_id IS NULL
           OR abs(m.xgoals_for - l.xg_for) > 1e-9
           OR abs(m.xgoals_against - l.xg_against) > 1e-9
        """,
    )
    assert bad == [], f"League table disagrees with Seattle's games: {bad}"


def test_opponent_strength_present(con) -> None:
    # Every match has an opponent strength, based on most of the opponent's season
    # (34 games minus its 1-3 games against Seattle).
    bad = rows(
        con,
        """
        SELECT m.match_id, m.opponent, m.opponent_xgd_pg, s.n_games
        FROM marts.dim_match AS m
        LEFT JOIN raw.asa_teams AS t ON t.team_name = m.opponent
        LEFT JOIN staging.stg_team_strength AS s
               ON s.season = m.season AND s.team_id = t.team_id
        WHERE m.opponent_xgd_pg IS NULL OR s.n_games NOT BETWEEN 31 AND 33
        """,
    )
    assert bad == [], f"Missing or thin opponent strength: {bad}"


@per_season
def test_season_totals_match_official_standings(con, season: int) -> None:
    official = config.OFFICIAL_STANDINGS.get(season)
    assert official is not None, f"No official standings for {season} in config.OFFICIAL_STANDINGS"
    points, gf, ga = rows(
        con,
        "SELECT sum(team_points), sum(goals_for), sum(goals_against) "
        "FROM marts.dim_match WHERE season = ?",
        [season],
    )[0]
    assert (points, gf, ga) == (official["points"], official["goals_for"], official["goals_against"])


# --- Appearances ---------------------------------------------------------------

def test_eleven_starters_per_match(con) -> None:
    bad = rows(
        con,
        """
        SELECT d.season, d.match_id, count(f.match_id) FILTER (WHERE f.started) AS starters
        FROM marts.dim_match AS d
        LEFT JOIN marts.fact_appearance AS f ON f.match_id = d.match_id
        GROUP BY d.season, d.match_id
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
    # One allowed exception: a player ASA has playing but FBref lists on the bench with
    # 0 minutes and no position (Arreaga in the resumed suspended match of 2024-04-30,
    # see CLAUDE.md). He is in FBref's squad, so `started` is still known.
    bad = rows(
        con,
        """
        SELECT player_id, match_id, started, minutes_fbref, position_played
        FROM marts.fact_appearance
        WHERE started IS NULL
           OR (position_played IS NULL AND NOT (minutes_fbref = 0 AND NOT started))
        """,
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
    # ASA appearances vs FBref players, per match. If the two sources disagree on who
    # played, one of them (or our join) is wrong. A player ASA has playing whom FBref
    # lists in the squad with 0 minutes (the suspended match of 2024-04-30, see
    # CLAUDE.md) is counted on the FBref side too.
    bad = rows(
        con,
        """
        WITH asa AS (
            SELECT game_id, count(*) AS n FROM staging.stg_asa_player_games GROUP BY 1
        ),
        fbref AS (
            SELECT game_id, count(*) FILTER (WHERE minutes_played > 0) AS n
            FROM staging.stg_fbref_lineups GROUP BY 1
        ),
        zero_minute_in_fbref AS (
            SELECT match_id AS game_id, count(*) AS n
            FROM marts.fact_appearance WHERE minutes_fbref = 0 GROUP BY 1
        )
        SELECT game_id, asa.n AS asa_n, fbref.n AS fbref_n, s.n AS zero_minute_in_fbref
        FROM asa
        FULL OUTER JOIN fbref USING (game_id)
        LEFT JOIN zero_minute_in_fbref AS s USING (game_id)
        WHERE asa.n IS DISTINCT FROM fbref.n + coalesce(s.n, 0)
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


def test_player_season_unique(con) -> None:
    dupes = rows(
        con, "SELECT player_id, season FROM marts.player_season GROUP BY ALL HAVING count(*) > 1"
    )
    assert dupes == []


def test_player_season_positions_complete(con) -> None:
    bad = rows(
        con,
        "SELECT player_id, season, primary_position FROM marts.player_season "
        "WHERE primary_position IS NULL OR position_group IS NULL OR position_group_fine IS NULL",
    )
    assert bad == [], f"Player-seasons without a position group: {bad}"


def test_position_groups_match_config(con) -> None:
    # Every group used in player_season must have a regulars count in config.
    groups = {g for (g,) in rows(con, "SELECT DISTINCT position_group FROM marts.player_season")}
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

def test_every_player_season_has_one_stint(con) -> None:
    bad = rows(
        con,
        """
        SELECT p.player_id, p.season, count(r.player_id) AS n
        FROM marts.player_season AS p
        LEFT JOIN marts.player_roster_stint AS r USING (player_id, season)
        GROUP BY p.player_id, p.season
        HAVING n <> 1
        """,
    )
    assert bad == []


def test_stint_dates_valid(con) -> None:
    # Dates filled, in order, and inside the stint's own season.
    bad = rows(
        con,
        """
        SELECT r.player_id, r.season, r.start_date, r.end_date
        FROM marts.player_roster_stint AS r
        JOIN (SELECT season, min(match_date) AS first, max(match_date) AS last
              FROM marts.dim_match GROUP BY season) AS s USING (season)
        WHERE r.start_date IS NULL OR r.end_date IS NULL OR r.start_date > r.end_date
           OR r.start_date < s.first OR r.end_date > s.last
        """,
    )
    assert bad == []


def test_no_appearance_outside_stint(con) -> None:
    bad = rows(
        con,
        """
        SELECT f.player_id, d.match_date, r.start_date, r.end_date
        FROM marts.fact_appearance AS f
        JOIN marts.dim_match AS d USING (match_id)
        LEFT JOIN marts.player_roster_stint AS r
               ON r.player_id = f.player_id AND r.season = d.season
        WHERE r.player_id IS NULL
           OR d.match_date NOT BETWEEN r.start_date AND r.end_date
        """,
    )
    assert bad == [], f"Appearances outside the roster stint: {bad}"


def test_roster_stints_csv_all_used(con) -> None:
    # A CSV row must match a player in a season he played: otherwise it is a typo, a
    # wrong season, or stale.
    unused = rows(
        con,
        """
        SELECT r.asa_player_id, r.player_name, r.season
        FROM raw.manual_roster_stints AS r
        ANTI JOIN marts.player_season AS p
               ON r.asa_player_id = p.player_id AND r.season = p.season
        """,
    )
    assert unused == [], f"roster_stints.csv rows matching no player-season: {unused}"


@per_season
def test_no_unresearched_transfers(con, season: int) -> None:
    # A player on the full-season default whose matchday squads that season start after
    # match 3 or end before match 32 may be an unresearched transfer: add him to
    # roster_stints.csv for that season (as joined / left / call_up, or
    # full_season_checked). The failure message is the research list.
    bad = rows(
        con,
        """
        WITH squads AS (
            SELECT m.player_id, min(l.match_date) AS first_squad, max(l.match_date) AS last_squad
            FROM staging.stg_fbref_lineups AS l
            JOIN staging.stg_player_id_map AS m ON l.player_name = m.fbref_player_name
            WHERE l.season = $season
            GROUP BY 1
        )
        SELECT r.player_id, p.player_name, s.first_squad, s.last_squad
        FROM marts.player_roster_stint AS r
        JOIN squads AS s USING (player_id)
        JOIN marts.dim_player AS p USING (player_id)
        WHERE r.season = $season
          AND r.stint_type = 'full_season_default'
          AND (s.first_squad > (SELECT match_date FROM marts.dim_match
                                WHERE season = $season AND match_number = 3)
            OR s.last_squad  < (SELECT match_date FROM marts.dim_match
                                WHERE season = $season AND match_number = 32))
        ORDER BY s.first_squad
        """,
        {"season": season},
    )
    assert bad == [], f"Possible unresearched transfers in {season}: {bad}"


# --- Regression: v1.0 ----------------------------------------------------------

# Fingerprints of the 2026 marts in v1.0 (git tag v1.0-2026), computed 2026-12-20 from
# the pre-Phase-6 warehouse: (row count, md5 of all rows sorted). Phase 6 adds seasons
# and columns but must not change a single 2026 value the v1.0 analysis used.
V1_FINGERPRINTS = {
    "dim_match": (
        "SELECT match_id, match_date, match_number, home_away, opponent, goals_for, "
        "goals_against, result, team_points FROM marts.dim_match WHERE season = 2026",
        (34, "a3f0f8ba59e98d598937e65fecb4b0fe"),
    ),
    "fact_appearance": (
        "SELECT a.player_id, a.match_id, a.started, a.minutes, a.minutes_fbref, "
        "a.position_played FROM marts.fact_appearance AS a "
        "JOIN marts.dim_match AS m USING (match_id) WHERE m.season = 2026",
        (535, "3d29e38d56717b0157f281780eaeef9a"),
    ),
    "player_roster_stint": (
        "SELECT player_id, start_date, end_date, stint_type "
        "FROM marts.player_roster_stint WHERE season = 2026",
        (32, "01c7b09dae6aa43e65566f7e34be305b"),
    ),
    "positions": (
        "SELECT player_id, primary_position, position_group, position_group_fine "
        "FROM marts.player_season WHERE season = 2026",
        (32, "cc30177657a7d61320975720786c65b8"),
    ),
}


@pytest.mark.parametrize("name", V1_FINGERPRINTS)
def test_2026_unchanged_from_v1(con, name: str) -> None:
    # The fingerprint query and table names are fixed in V1_FINGERPRINTS above, never
    # user input, so building the SQL text from them is safe.
    sql, expected = V1_FINGERPRINTS[name]
    got = rows(
        con,
        f"SELECT count(*), md5(string_agg(CAST(t AS VARCHAR), '|' "
        f"ORDER BY CAST(t AS VARCHAR))) FROM ({sql}) AS t",
    )[0]
    assert got == expected, f"2026 {name} differs from v1.0: compare with the v1.0-2026 tag"
