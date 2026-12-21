-- One row per Seattle player per season with regular-season minutes in that season.
-- (Moved here from dim_player in Phase 6: a player's position can change between
-- seasons. The rules are the same as v1.0, applied within each season.)
--
-- primary_position: ONE position per player per season (used to pick regulars and
-- replacement level), chosen in this order:
--   1. his most common FBref STARTING position that season. FBref gives detailed
--      positions (CB, DM, ...) only to starters.
--   2. if he never started that season: his most common FBref position as a sub
--      (broad DF/MF/FW), i.e. what he actually played in those matches.
--   3. if neither exists: ASA's label (primary_general_position).
-- position_source records which rule was used.
-- Ties in 1 or 2 are broken alphabetically so the result is reproducible.

CREATE OR REPLACE TABLE marts.player_season AS
WITH player_seasons AS (
    SELECT DISTINCT player_id, season
    FROM staging.stg_asa_player_games
),

played AS (
    -- FBref rows for matches he actually played, labeled with his ASA player_id.
    SELECT m.player_id, l.season, l.is_starter, l.primary_position
    FROM staging.stg_player_id_map AS m
    INNER JOIN staging.stg_fbref_lineups AS l
            ON l.player_name = m.fbref_player_name
    WHERE l.minutes_played > 0
),

position_counts AS (
    SELECT
        player_id,
        season,
        primary_position,
        count(*) FILTER (WHERE is_starter) AS n_starts,
        count(*) AS n_played
    FROM played
    GROUP BY player_id, season, primary_position
),

ranked AS (
    SELECT
        player_id,
        season,
        primary_position,
        n_starts,
        -- Rank starts first; only for players with no starts does n_played decide.
        row_number() OVER (
            PARTITION BY player_id, season
            ORDER BY n_starts DESC, n_played DESC, primary_position
        ) AS rn
    FROM position_counts
),

best AS (
    SELECT
        player_id,
        season,
        primary_position,
        CASE WHEN n_starts > 0 THEN 'fbref_starts' ELSE 'fbref_subs' END AS position_source
    FROM ranked
    WHERE rn = 1
)

SELECT
    ps.player_id,
    ps.season,
    COALESCE(b.primary_position, p.primary_general_position) AS primary_position,
    CASE WHEN b.primary_position IS NOT NULL THEN b.position_source ELSE 'asa' END
        AS position_source,
    g.position_group,
    g.position_group_fine
FROM player_seasons AS ps
LEFT JOIN best AS b
       ON b.player_id = ps.player_id
      AND b.season = ps.season
LEFT JOIN raw.asa_players AS p ON p.player_id = ps.player_id
-- LEFT JOIN: an unmapped position code leaves NULL groups, which the checks catch.
LEFT JOIN raw.manual_position_groups AS g
       ON g.fbref_position = COALESCE(b.primary_position, p.primary_general_position);
