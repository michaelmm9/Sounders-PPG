-- One row per Seattle player with regular-season minutes (32).
--
-- primary_position: ONE position per player (used to pick regulars and replacement
-- level), chosen in this order:
--   1. his most common FBref STARTING position. FBref gives detailed positions
--      (CB, DM, ...) only to starters.
--   2. if he never started: his most common FBref position as a sub (broad DF/MF/FW),
--      i.e. what he actually played in those matches.
--   3. if neither exists: ASA's season label (primary_general_position).
-- position_source records which rule was used.
-- Ties in 1 or 2 are broken alphabetically so the result is reproducible.
-- (No player had a tie in 2026.)

CREATE OR REPLACE TABLE marts.dim_player AS
WITH played AS (
    -- FBref rows for matches he actually played, labeled with his ASA player_id.
    SELECT m.player_id, l.is_starter, l.primary_position
    FROM staging.stg_player_id_map AS m
    INNER JOIN staging.stg_fbref_lineups AS l
            ON l.player_name = m.fbref_player_name
    WHERE l.minutes_played > 0
),

position_counts AS (
    SELECT
        player_id,
        primary_position,
        count(*) FILTER (WHERE is_starter) AS n_starts,
        count(*) AS n_played
    FROM played
    GROUP BY player_id, primary_position
),

ranked AS (
    SELECT
        player_id,
        primary_position,
        n_starts,
        -- Rank starts first; only for players with no starts does n_played decide.
        row_number() OVER (
            PARTITION BY player_id
            ORDER BY n_starts DESC, n_played DESC, primary_position
        ) AS rn
    FROM position_counts
),

best AS (
    SELECT
        player_id,
        primary_position,
        CASE WHEN n_starts > 0 THEN 'fbref_starts' ELSE 'fbref_subs' END AS position_source
    FROM ranked
    WHERE rn = 1
)

SELECT
    m.player_id,
    m.asa_player_name AS player_name,
    m.fbref_player_name,
    COALESCE(b.primary_position, p.primary_general_position) AS primary_position,
    CASE WHEN b.primary_position IS NOT NULL THEN b.position_source ELSE 'asa' END
        AS position_source,
    g.position_group,
    g.position_group_fine
FROM staging.stg_player_id_map AS m
LEFT JOIN best AS b ON m.player_id = b.player_id
LEFT JOIN raw.asa_players AS p ON m.player_id = p.player_id
-- LEFT JOIN: an unmapped position code leaves NULL groups, which the checks catch.
LEFT JOIN raw.manual_position_groups AS g
       ON g.fbref_position = COALESCE(b.primary_position, p.primary_general_position);
