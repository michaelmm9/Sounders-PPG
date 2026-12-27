-- One row per team per season: its strength as xG difference per game (xG for minus xG
-- against), the opponent-strength control for the analysis (decided 2026-12-26).
--
-- Games AGAINST SEATTLE are left out. Those games depend partly on Seattle's lineup: if a
-- weak Seattle XI concedes good chances, the opponent's xGD rises, and the model would
-- read "he faced a strong opponent" partly because of the player himself. Using each
-- team's other games (31-33 of 34) breaks that loop.
--
-- Season-long, so a team counts as equally strong all season (transfers and coaching
-- changes ignored). Why xGD and not points: it is the steadier measure of how good a
-- team is, with less luck in it.

CREATE OR REPLACE VIEW staging.stg_team_strength AS
WITH seattle AS (
    SELECT team_id
    FROM raw.asa_teams
    WHERE team_name = 'Seattle Sounders FC'
)

SELECT
    tg.season,
    tg.team_id,
    count(*) AS n_games,                              -- games the strength is based on
    avg(tg.xg_for - tg.xg_against) AS xgd_per_game
FROM staging.stg_league_team_games AS tg
WHERE tg.opponent_id NOT IN (SELECT team_id FROM seattle)
GROUP BY tg.season, tg.team_id;
