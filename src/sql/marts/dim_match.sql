-- One row per Seattle MLS regular-season match (34).
-- match_number = Seattle's game number by date (1-34). ASA's matchday is the league
-- week, not Seattle's game number, so it is deliberately left out.

CREATE OR REPLACE TABLE marts.dim_match AS
SELECT
    g.game_id AS match_id,
    g.match_date,
    CAST(row_number() OVER (ORDER BY g.kickoff_local) AS INTEGER) AS match_number,
    g.home_away,
    t.team_name AS opponent,
    g.goals_for,
    g.goals_against,
    g.goals_for - g.goals_against AS goal_diff,   -- secondary outcome
    g.result,
    g.team_points
FROM staging.stg_asa_games AS g
LEFT JOIN raw.asa_teams AS t ON g.opponent_id = t.team_id
ORDER BY g.match_date;
