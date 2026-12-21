-- One row per Seattle player per season with minutes: the dates he was with the club.
-- Rule: every player is with the club for the whole season (first to last regular-season
-- match of THAT season) unless data/manual/roster_stints.csv says otherwise.
-- Why this default: absences inside the stint count as "missed" whatever the reason
-- (injury, rotation, unused sub). Only joining or leaving the club shortens a stint.
-- The CSV holds researched transfers, loans and call-ups (with sources), plus players
-- checked and confirmed as full season (stint_type = 'full_season_checked').
-- Each CSV row applies to one season (its `season` column).
-- An empty start_date/end_date in the CSV means "season start"/"season end".

CREATE OR REPLACE VIEW staging.stg_roster_stints AS
WITH seasons AS (
    SELECT season, min(match_date) AS season_start, max(match_date) AS season_end
    FROM staging.stg_asa_games
    GROUP BY season
),

player_seasons AS (
    -- A player gets a stint only in seasons where he played (same rule as v1.0).
    SELECT DISTINCT player_id, season
    FROM staging.stg_asa_player_games
)

SELECT
    ps.player_id,
    m.asa_player_name AS player_name,
    ps.season,
    COALESCE(CAST(r.start_date AS DATE), s.season_start) AS start_date,
    COALESCE(CAST(r.end_date AS DATE), s.season_end) AS end_date,
    COALESCE(r.stint_type, 'full_season_default') AS stint_type
FROM player_seasons AS ps
INNER JOIN staging.stg_player_id_map AS m ON m.player_id = ps.player_id
INNER JOIN seasons AS s ON s.season = ps.season
LEFT JOIN raw.manual_roster_stints AS r
       ON r.asa_player_id = ps.player_id
      AND r.season = ps.season;
