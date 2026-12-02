-- One row per Seattle player with minutes: the dates he was with the club.
-- Rule: every player is with the club for the whole season (first to last regular-season
-- match) unless data/manual/roster_stints.csv says otherwise.
-- Why this default: absences inside the stint count as "missed" whatever the reason
-- (injury, rotation, unused sub). Only joining or leaving the club shortens a stint.
-- The CSV holds researched transfers, loans and call-ups (with sources), plus players
-- checked and confirmed as full season (stint_type = 'full_season_checked').
-- An empty start_date/end_date in the CSV means "season start"/"season end".

CREATE OR REPLACE VIEW staging.stg_roster_stints AS
WITH season AS (
    SELECT min(match_date) AS season_start, max(match_date) AS season_end
    FROM staging.stg_asa_games
)

SELECT
    m.player_id,
    m.asa_player_name AS player_name,
    COALESCE(CAST(r.start_date AS DATE), s.season_start) AS start_date,
    COALESCE(CAST(r.end_date AS DATE), s.season_end) AS end_date,
    COALESCE(r.stint_type, 'full_season_default') AS stint_type
FROM staging.stg_player_id_map AS m
CROSS JOIN season AS s
LEFT JOIN raw.manual_roster_stints AS r ON m.player_id = r.asa_player_id;
