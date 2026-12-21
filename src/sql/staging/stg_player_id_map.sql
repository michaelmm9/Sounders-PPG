-- One row per Seattle player with regular-season minutes in any season:
-- ASA player_id <-> FBref name. IDs don't change between seasons, so neither does the map.
-- FBref lineups carry no player ID, so the FBref name is the key on that side.
-- Matching, in order of priority:
--   1. data/manual/player_id_overrides.csv (human-confirmed, with a reason) always wins.
--   2. Otherwise an exact match on the normalized name (lowercase, accents removed),
--      which handles spellings like Joveljic / Joveljić.
-- Fuzzy similarity (jaro_winkler_similarity) is used to FIND candidates for the overrides
-- file, never to decide a match automatically: Alex and Cristian Roldan are both on
-- this team, so a near-match could pick the wrong brother.
-- Players unmatched by both methods get a NULL fbref_player_name (caught by checks).

CREATE OR REPLACE VIEW staging.stg_player_id_map AS
WITH asa AS (
    SELECT DISTINCT p.player_id, p.player_name
    FROM staging.stg_asa_player_games AS pg
    INNER JOIN raw.asa_players AS p ON pg.player_id = p.player_id
),

fbref AS (
    -- Players with minutes only: bench-only players never appear in ASA.
    SELECT DISTINCT player_name
    FROM staging.stg_fbref_lineups
    WHERE minutes_played > 0
),

exact AS (
    SELECT a.player_id, f.player_name AS fbref_player_name
    FROM asa AS a
    INNER JOIN fbref AS f
            ON strip_accents(lower(a.player_name)) = strip_accents(lower(f.player_name))
)

SELECT
    a.player_id,
    a.player_name AS asa_player_name,
    COALESCE(o.fbref_player_name, e.fbref_player_name) AS fbref_player_name,
    CASE
        WHEN o.fbref_player_name IS NOT NULL THEN 'override'
        WHEN e.fbref_player_name IS NOT NULL THEN 'exact'
    END AS match_method
FROM asa AS a
LEFT JOIN raw.manual_player_id_overrides AS o ON a.player_id = o.asa_player_id
LEFT JOIN exact AS e ON a.player_id = e.player_id;
