-- One row per Seattle MLS regular-season match (34 per season).
-- match_number = Seattle's game number by date WITHIN the season (1-34, restarting each
-- season), so the v1.0 numbering of 2026 is unchanged. ASA's matchday is the league
-- week, not Seattle's game number, so it is deliberately left out.

CREATE OR REPLACE TABLE marts.dim_match AS
SELECT
    g.game_id AS match_id,
    g.season,
    g.match_date,
    CAST(row_number() OVER (PARTITION BY g.season ORDER BY g.kickoff_local) AS INTEGER)
        AS match_number,
    g.home_away,
    t.team_name AS opponent,
    g.goals_for,
    g.goals_against,
    g.goals_for - g.goals_against AS goal_diff,   -- secondary outcome
    g.result,
    g.team_points,
    g.xpoints_for,                                -- xG outcome (expected points)
    g.xpoints_against,
    g.xgoals_for,
    g.xgoals_against,
    -- Opponent strength: the opponent's xG difference per game in that season, from
    -- its games against teams other than Seattle (see stg_team_strength).
    s.xgd_per_game AS opponent_xgd_pg
FROM staging.stg_asa_games AS g
LEFT JOIN raw.asa_teams AS t ON g.opponent_id = t.team_id
LEFT JOIN staging.stg_team_strength AS s
       ON s.season = g.season AND s.team_id = g.opponent_id
ORDER BY g.match_date;
