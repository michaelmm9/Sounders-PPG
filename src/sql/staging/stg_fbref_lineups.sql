-- One row per Seattle player in the matchday squad (starters + bench) per MLS
-- regular-season game (FBref), all seasons. Unused substitutes are kept: minutes_played = 0.
-- Linked to ASA's game_id by local match date (Seattle never plays twice on one day,
-- and dates are unique across seasons).

CREATE OR REPLACE VIEW staging.stg_fbref_lineups AS
SELECT
    g.game_id,                                          -- ASA's ID: the key used in the marts
    g.season,
    s.game_id AS fbref_game_id,                         -- kept for tracing back to FBref
    g.match_date,
    l.player AS player_name,
    l.jersey_number,
    l.is_starter,
    l.position,                                         -- as given, e.g. 'FW,MF'
    split_part(l.position, ',', 1) AS primary_position, -- first listed = starting position
    l.minutes_played
FROM raw.fbref_lineups as l
-- Lineups and schedule are both per season; joining on season too keeps a game label
-- from ever matching a game in another season.
INNER JOIN raw.fbref_schedule as s
        ON l.game = s.game
       AND l.season = s.season
INNER JOIN staging.stg_asa_games as g
        ON g.match_date = CAST(s.date AS DATE)
WHERE l.team = 'Seattle Sounders'
    AND s.round = 'Regular Season';
