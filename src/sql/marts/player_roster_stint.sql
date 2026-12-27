-- One row per player per season: the dates he was with the club (always filled, never
-- NULL). All the logic lives in staging.stg_roster_stints; the mart stores it as a table.

CREATE OR REPLACE TABLE marts.player_roster_stint AS
SELECT player_id, season, start_date, end_date, stint_type
FROM staging.stg_roster_stints;
