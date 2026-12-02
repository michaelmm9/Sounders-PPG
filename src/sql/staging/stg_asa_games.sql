CREATE OR REPLACE VIEW staging.stg_asa_games AS
WITH seattle AS (
    SELECT team_id 
    FROM raw.asa_teams
    WHERE team_name = 'Seattle Sounders FC'
),

seattle_games AS (
    SELECT
        g.game_id,
        timezone('America/Los_Angeles', CAST(g.date_time_UTC as TIMESTAMPTZ)) AS kickoff_local,
        CASE WHEN g.home_team_id = s.team_id THEN 'H' ELSE 'A' END AS home_away,
        CASE WHEN g.home_team_id = s.team_id THEN g.away_team_id ELSE g.home_team_id END AS opponent_id,
        CASE WHEN g.home_team_id = s.team_id THEN g.home_score ELSE g.away_score END AS goals_for,
        case WHEN g.home_team_id = s.team_id THEN g.away_score ELSE g.home_score END AS goals_against
    FROM raw.asa_games g
    CROSS JOIN seattle s
    WHERE NOT g.knockout_game
        AND s.team_id IN (g.home_team_id, g.away_team_id)
)
SELECT
    game_id,
    kickoff_local,
    CAST(kickoff_local AS DATE) AS match_date,
    home_away,
    opponent_id,
    goals_for,
    goals_against,
    CASE
        WHEN goals_for > goals_against THEN 'W'
        WHEN goals_for = goals_against THEN 'D'
        ELSE 'L'
    END AS result,
    CASE
        WHEN goals_for > goals_against THEN 3
        WHEN goals_for = goals_against THEN 1
        ELSE 0
    END AS team_points
FROM seattle_games;


