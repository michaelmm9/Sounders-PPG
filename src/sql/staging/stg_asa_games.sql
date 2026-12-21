-- One row per Seattle MLS regular-season game (ASA), all seasons in config.SEASONS.
-- Playoff games are dropped (knockout_game). ASA has no home/away or for/against
-- columns, so they are derived from whether Seattle is the home team.
-- season comes from the raw folder name (season=2026), via hive partitioning.

CREATE OR REPLACE VIEW staging.stg_asa_games AS
WITH seattle AS (
    SELECT team_id
    FROM raw.asa_teams
    WHERE team_name = 'Seattle Sounders FC'
),

seattle_games AS (
    SELECT
        g.game_id,
        g.season,
        timezone('America/Los_Angeles', CAST(g.date_time_UTC as TIMESTAMPTZ)) AS kickoff_local,
        g.home_team_id = s.team_id AS is_home,
        CASE WHEN g.home_team_id = s.team_id THEN g.away_team_id ELSE g.home_team_id END AS opponent_id,
        CASE WHEN g.home_team_id = s.team_id THEN g.home_score ELSE g.away_score END AS goals_for,
        CASE WHEN g.home_team_id = s.team_id THEN g.away_score ELSE g.home_score END AS goals_against
    FROM raw.asa_games g
    CROSS JOIN seattle s
    WHERE NOT g.knockout_game
        AND s.team_id IN (g.home_team_id, g.away_team_id)
)

SELECT
    sg.game_id,
    sg.season,
    sg.kickoff_local,
    CAST(sg.kickoff_local AS DATE) AS match_date,
    CASE WHEN sg.is_home THEN 'H' ELSE 'A' END AS home_away,
    sg.opponent_id,
    sg.goals_for,
    sg.goals_against,
    CASE
        WHEN sg.goals_for > sg.goals_against THEN 'W'
        WHEN sg.goals_for = sg.goals_against THEN 'D'
        ELSE 'L'
    END AS result,
    CASE
        WHEN sg.goals_for > sg.goals_against THEN 3
        WHEN sg.goals_for = sg.goals_against THEN 1
        ELSE 0
    END AS team_points,
    -- Expected points: the points Seattle's chances deserved (xG outcome, decided
    -- 2026-12-20). Same home/away -> for/against logic as goals.
    CASE WHEN sg.is_home THEN x.home_xpoints ELSE x.away_xpoints END AS xpoints_for,
    CASE WHEN sg.is_home THEN x.away_xpoints ELSE x.home_xpoints END AS xpoints_against,
    -- ASA's team-level xG. Its exact definition (vs player_xgoals) is still to be
    -- checked against ASA's glossary before it is used as an outcome.
    CASE WHEN sg.is_home THEN x.home_team_xgoals ELSE x.away_team_xgoals END AS xgoals_for,
    CASE WHEN sg.is_home THEN x.away_team_xgoals ELSE x.home_team_xgoals END AS xgoals_against
FROM seattle_games AS sg
-- LEFT JOIN: a game without an xG row keeps its result, with NULL xG (caught by tests).
LEFT JOIN raw.asa_game_xgoals AS x ON x.game_id = sg.game_id;
