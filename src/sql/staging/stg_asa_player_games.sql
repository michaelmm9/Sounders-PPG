-- One row per Seattle player per MLS regular-season game (ASA), all seasons.
-- Regular season only: inner join to staging.stg_asa_games, which excludes playoff games.

CREATE OR REPLACE VIEW staging.stg_asa_player_games AS
WITH seattle AS (
    SELECT team_id
    FROM raw.asa_teams
    WHERE team_name = 'Seattle Sounders FC'
)
SELECT pg.game_id, g.season, pg.player_id, pg.minutes_played, pg.general_position
FROM raw.asa_player_games pg
INNER JOIN staging.stg_asa_games g ON pg.game_id = g.game_id
CROSS JOIN seattle s
WHERE pg.team_id = s.team_id;
