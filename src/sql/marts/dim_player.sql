-- One row per Seattle player with regular-season minutes in any season.
-- Only fields that don't change between seasons. A player's position can change from
-- one season to the next, so it lives in marts.player_season.

CREATE OR REPLACE TABLE marts.dim_player AS
SELECT
    m.player_id,
    m.asa_player_name AS player_name,
    m.fbref_player_name
FROM staging.stg_player_id_map AS m;
