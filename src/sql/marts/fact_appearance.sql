-- One row per player per match he appeared in (minutes > 0), all seasons (535 in 2026).
-- No season column: match_id is unique across seasons, and dim_match carries the season.
-- "Did not play" rows are never stored: the analysis derives them by crossing
-- player_roster_stint with dim_match and left-joining this table.
--
-- Sources: ASA defines who appeared and the minutes (stoppage time included);
-- FBref adds started and position_played, which ASA does not have.
-- The FBref join needs TWO keys: the match (game_id) AND the player (his mapped FBref
-- name). Joining on the name alone would match him to every game he played.

CREATE OR REPLACE TABLE marts.fact_appearance AS
SELECT
    a.player_id,
    a.game_id AS match_id,
    l.is_starter AS started,
    CAST(a.minutes_played AS INTEGER) AS minutes,   -- ASA: defines the >= 45 threshold
    l.minutes_played AS minutes_fbref,              -- FBref: capped at 90, kept for reference
    l.primary_position AS position_played           -- FBref code, e.g. CB / DM / FW
FROM staging.stg_asa_player_games AS a
INNER JOIN staging.stg_player_id_map AS m
        ON a.player_id = m.player_id
-- LEFT JOIN so a failed FBref match shows up as NULL started (caught by tests)
-- instead of silently dropping the appearance.
LEFT JOIN staging.stg_fbref_lineups AS l
       ON l.game_id = a.game_id
      AND l.player_name = m.fbref_player_name;
