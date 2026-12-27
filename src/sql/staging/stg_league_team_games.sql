-- One row per TEAM per MLS regular-season game: every game appears twice, once from each
-- side. All teams, all seasons in config.SEASONS. Used for opponent strength.
-- ASA's game xG has home/away columns only; as in stg_asa_games, they become for/against
-- from the team's point of view. Playoff games are dropped (knockout_game).
-- xG is ASA's team-level xG (team_xgoals), the same column stg_asa_games uses for Seattle.

CREATE OR REPLACE VIEW staging.stg_league_team_games AS
WITH games AS (
    SELECT
        g.game_id,
        g.season,
        g.home_team_id,
        g.away_team_id,
        x.home_team_xgoals,
        x.away_team_xgoals
    FROM raw.asa_league_games AS g
    -- LEFT JOIN: a game without an xG row keeps its row, with NULL xG (caught by tests).
    LEFT JOIN raw.asa_league_game_xgoals AS x ON x.game_id = g.game_id
    WHERE NOT g.knockout_game
)

SELECT
    game_id, season,
    home_team_id AS team_id,
    away_team_id AS opponent_id,
    TRUE AS is_home,
    home_team_xgoals AS xg_for,
    away_team_xgoals AS xg_against
FROM games

UNION ALL

SELECT
    game_id, season,
    away_team_id AS team_id,
    home_team_id AS opponent_id,
    FALSE AS is_home,
    away_team_xgoals AS xg_for,
    home_team_xgoals AS xg_against
FROM games;
