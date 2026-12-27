# Sounders PPG: Points Per Game With vs. Without Each Player
 
## Project goal
 
Find out which Seattle Sounders players matter most to results by comparing the team's
points per game (PPG) in MLS matches each player played against matches he missed.
 
For every player, compute two metrics:
 
1. **On/off difference:** team PPG with him minus team PPG without him (only matches
   he was on the roster for).
2. **PPG above replacement:** team PPG with him minus the PPG of replacement-level
   players at his position (see "Metric definitions").
This is a portfolio-style data science project, so the pipeline (warehouse, SQL
models, tests, analysis, write-up) matters as much as the final numbers.
 
## Scope (decided)
 
- **Team:** Seattle Sounders FC
- **Season:** 2026 MLS regular season (34 matches, ended Nov 7, 2026). If the data
  source has not fully processed 2026, fall back to 2025 and note it in the README.
  v1.0 (git tag `v1.0-2026`) is the single-season analysis.
- **Seasons, Phase 6 (decided 2026-12-20):** 2024, 2025 and 2026. Results are compared
  *within* a season, never across: regulars, replacement pools and on/off are computed
  per season, then combined. Why: pooling all matches as one lump would let differences
  in team strength between seasons pass as player effects.
- **Competitions:** MLS regular season only. No playoffs, Leagues Cup, CCC or US Open Cup.
- **Absence reasons:** out of scope. A player either played or did not.
## Tech stack
 
- Python 3.11+, managed with a virtual environment (`.venv`) and `requirements.txt`
- **DuckDB** as the local warehouse (`data/warehouse.duckdb`)
- **pandas** for analysis, **matplotlib** for plots
- **itscalledsoccer** (American Soccer Analysis API client): primary data source
- **soccerdata**: FBref match logs (starts and per-match position) and lineup sources
- **pytest** for data tests
- Optional stretch: **dbt-duckdb** for the SQL transformation layer
## Repository layout
 
```
sounders-ppg/
├── CLAUDE.md
├── README.md                # project write-up, findings, caveats
├── requirements.txt
├── config.py                # season, team name, thresholds, paths
├── data/
│   ├── raw/                 # untouched API/scrape output (Parquet), gitignored
│   ├── manual/              # hand-curated CSVs (roster stints, ID mapping fixes)
│   └── warehouse.duckdb     # gitignored
├── src/
│   ├── ingest/
│   │   ├── asa.py           # pull games, players, player-game minutes from ASA
│   │   └── fbref.py         # pull match logs (start, position) via soccerdata
│   ├── load.py              # load raw Parquet into DuckDB raw schema
│   └── sql/
│       ├── staging/         # stg_* views: clean, rename, type-cast
│       └── marts/           # dim_player, dim_match, fact_appearance, player_roster_stint
├── analysis/
│   ├── metrics.py           # on/off and above-replacement calculations
│   ├── uncertainty.py       # bootstrap over matches
│   └── notebooks/           # exploration and final figures
├── tests/
│   └── test_data_quality.py
└── outputs/
    ├── figures/
    └── tables/
```
 
## Warehouse schema
 
Three layers in DuckDB: `raw` → `staging` → `marts`.
 
**`marts.dim_player`:** player_id (ASA ID), player_name, primary_position, fbref_id
 
**`marts.dim_match`:** match_id, match_date, matchday, home_away, opponent,
goals_for, goals_against, result (W/D/L), team_points (3/1/0)
 
**`marts.fact_appearance`:** one row per player per match he appeared in:
player_id, match_id, started (bool), minutes, position_played
 
**`marts.player_roster_stint`:** player_id, start_date, end_date, stint_type (dates always
filled; whole season unless a transfer, loan or call-up says otherwise)
 
"Did not play" rows are **never stored**. Derive them by crossing roster stints with
matches and left-joining appearances.
 
## Metric definitions
 
- **Eligible matches** for a player = MLS matches whose date falls inside his roster
  stint. Matches before he signed or after he left are excluded from both sides.
- **Played (primary definition):** started the match.
  **Sensitivity check:** minutes >= 45, using FBref minutes (capped at 90).
  "Any minutes > 0" was dropped (2026-12-03): short sub appearances are mostly decided
  by the score at the time, so they measure game state more than the player.
- **On/off difference** = mean(team_points | played) − mean(team_points | eligible and not played)
- **Replacement level:** for each position, "regulars" are the top N players by minutes
  (defaults: GK 1, DEF 4, MID 5, FWD 1; set in `config.py`). Everyone else at that
  position is replacement level. The counts match Seattle's 4-2-3-1, used in 30 of 34
  matches, with AM counted as MID. The original 4-4-2 split (MID 4, FWD 2) contradicted
  the data. Fine-split counts: GK 1, CB 2, FB 2, DM-CM 2, AM-wide 3, ST 1.
- **Replacement PPG (per position)** = team PPG averaged over every *appearance* by a
  replacement-level player at that position (pooled by appearance, not averaged per player).
  "Appearance" follows the run's "played" definition: in the primary (started) run the
  pool is replacement players' starts. Comparing starts with sub appearances would not
  be like for like.
- **PPG above replacement** = player's with-PPG − replacement PPG for his position.
- **Phase 4 decisions (agreed 2026-12-02):**
  - Regulars are ranked by total minutes (primary). Sensitivity run: minutes per
    eligible match, which treats mid-season signings like Joveljić fairly.
  - In the fine-split run, players who never started (broad DF/MF code) join the pool
    of their ASA `general_position`: Gaffney FB, Sandnes CB, Jauregui FB.
  - The replacement pool includes the player himself (primary). A leave-one-out
    version is reported alongside it.
  - GK: Thomas started all 34 (n_missed = 0), so no estimate. Reported separately.
- **Phase 4 decisions (agreed 2026-12-05):**
  - Per-match ranking: a player needs at least 10 eligible matches to be a regular
    (`MIN_ELIGIBLE_FOR_PER_MATCH`). Without it, Edson Carli (1 match, 63 minutes) ranked
    3rd in MID. 10 keeps Joveljić (14) and drops short call-ups.
  - A replacement pool needs at least 10 appearances (`MIN_REPLACEMENT_POOL`); smaller
    pools give NaN, reported as "not estimable". Why: in the fine split the FB pool was a
    single start (Baker, a win), so both regular full-backs came out near −1.7. Pools go
    by primary position, and FB absences were mostly covered by players whose primary
    position is CB.
  - Ranking agreement is measured with a rank correlation (`.rank()` then `.corr()`,
    equal to Spearman without scipy). Broad vs fine, players with 5+ starts: 0.94
    without FB.
- **Player position (for replacement level):** one position per player, not per match:
  the player's most common FBref *starting* position. Players who never started fall
  back to their broad FBref code (DF/MF/FW), then to ASA's `general_position`. Why:
  FBref gives detailed positions only to starters (subs get DF/MF/FW), and
  replacement-level players appear mostly as subs. Stored as `dim_player.primary_position`.
- **Position groups** map FBref codes in `data/manual/position_groups.csv`
  (`fbref_position, position_group, position_group_fine, reason`):
  - Primary: 4 groups (GK/DEF/MID/FWD). Every player maps, and groups are large enough
    for a stable replacement PPG.
  - Sensitivity: a finer split (GK / CB / FB / DM-CM / AM-wide / ST) with its own
    regular counts in `config.py`. Report whether the rankings hold up.
  - Why not detailed positions as primary: about 8 groups across 37 players leaves some
    groups with 1–2 replacement players and under 10 appearances.
- **Secondary outcome:** repeat both metrics using goal difference per match instead of
  points. Report whether the rankings broadly agree.
- **Phase 6 decisions (agreed 2026-12-20 to 2026-12-26):**
  - Pooling across seasons: weighted mean of per-season values. On/off weight =
    n_played·n_missed/(n_played+n_missed) (inverse variance of a difference of two
    means); above-replacement weight = n_played. A season with a NaN value gets weight 0.
    Code: `results_by_season`, `pool_seasons`, `weighted_pool` in `analysis/metrics.py`.
  - Bootstrap: matches resampled *within* each season, seed `RANDOM_SEED + season` (one
    shared seed would tie the seasons' draws together). Each resample is pooled with the
    real seasons' fixed weights, as regulars are fixed. `attach_intervals` blanks an
    interval whose point estimate is NaN (GK above replacement). Code: `bootstrap_by_season`,
    `pool_bootstrap` in `analysis/uncertainty.py`.
  - Outcomes: points stays primary (the original question); xPoints is the less noisy
    check (SD 0.71 vs 1.30 per match). xGD was checked and set aside (see Data findings).
  - **Ridge plus-minus** (`09_ridge_plus_minus.ipynb`): one row per match, outcome
    xPoints; a 0/1 column per starter (penalized); season dummies (no global intercept),
    home and opponent strength as unpenalized controls. numpy closed form (scikit-learn
    isn't installed). λ chosen by leave-one-match-out CV against a season + home (+
    opponent) baseline; λ = 20 (flat minimum 20–50). A permutation test (lineups shuffled
    within season, best λ re-searched each time) checks the gain over the baseline.
    Effects read as xPoints vs an average starter, shrunk toward 0: report order and
    direction, not exact sizes. Figures show outfield players with 10+ starts.
  - On points no λ beats the baseline, so ridge is reported on xPoints only.
  - **Opponent strength** (decided 2026-12-26): the opponent's season xGD per game from
    ASA league-wide game xG, excluding its games against Seattle (those depend partly on
    Seattle's lineup). `staging.stg_team_strength` → `dim_match.opponent_xgd_pg`.
    Season-long, so form and mid-season changes are ignored. It barely moved the player
    effects: Seattle's schedule was balanced across players' starts.
## Statistical caveats (must appear in the write-up)
 
- Small samples: report n_played and n_missed for every player. Flag players with
  fewer than 5 matches on either side.
- Uncertainty: bootstrap by resampling *matches* (not players), 2,000+ resamples, and
  report 90% intervals. Both terms of each difference are recomputed inside each resample.
- Collinearity: players who usually play together or miss the same matches get credited
  with the same effect. Report pairwise co-appearance rates for the top players.
- Selection: absences are not random (rotation, home/away, opponent strength). Check
  the home/away split of each player's absences. (Phase 6: ridge controls for home and
  opponent strength; on/off still doesn't.)
- Goalkeepers are reported separately.
- These are descriptive associations, not causal effects.
## Data findings (verified in Phase 1 exploration)

Checked in `analysis/notebooks/01_explore_asa.ipynb` against the 2026 data.

**ASA client (itscalledsoccer)**
- Every method returns a **Polars** DataFrame. Convert with `.to_pandas()` on arrival.
- Always pass `leagues="mls"`. With no league, `get_games` queries every league and
  crashes (ShapeError) when the others return empty tables.
- Stats functions forward unknown keyword args to the API unchecked, so a misspelled
  filter can be silently ignored. Use the documented names (`split_by_games`,
  `team_ids`, `season_name`) and verify the output.
- `get_players` downloads the full player list and filters locally. Its `season_name`
  mixes lists and single values (records come from several leagues), which Parquet
  can't store. `asa.py` normalizes it to a list of strings. It's a format-only fix
  that loses no information.

**Games (`get_games`)**
- 2026 Seattle returns **35 games: 34 regular season + 1 playoff** (lost on penalties,
  Nov 20). Separate them with `knockout_game`. All 35 are `status == "FullTime"`.
- `matchday` is the **league week**, not Seattle's game number (finale = matchday 35).
  Never count or join on it; order Seattle's games by date.
- No home/away column: derive from `home_team_id == team_id`. Same for goals_for/against.
- `date_time_utc` is a UTC **string**. Evening kickoffs fall on the next UTC day, so
  convert to America/Los_Angeles before deriving match_date.
- Only team IDs, no names: opponent names come from `get_teams`.

**Player-game stats (`get_player_xgoals(split_by_games=True)`)**
- Grain: one row per player per game (no duplicates). Includes goalkeepers.
- Only players who played: minutes 3–112 (stoppage time included), no zero rows.
- **No "started" flag.** Starts (the primary "played" definition) must come from FBref.
- 14–17 players per regular-season game; 17 implies an extra substitution (likely a
  concussion sub). Confirm against FBref.
- `general_position` is ASA's most-common-position label (GK/CB/FB/DM/CM/AM/W/ST), not
  necessarily the position in that game. Prefer FBref's per-match position.

**FBref (soccerdata)**
- MLS is not built into soccerdata. It is registered in `soccerdata/config/league_dict.json`
  (committed), and `SOCCERDATA_DIR` must point at `soccerdata/` *before* soccerdata is imported.
- soccerdata treats 2026 as "in progress" until December and skips the cache, so use
  `force_cache=True`.
- FBref `game_id` ≠ ASA `game_id`, and team names differ ("Seattle Sounders",
  "Minnesota Utd"). Link games across sources on **local date + teams**.
- `read_lineup` returns the matchday squad for **both teams**: `is_starter` (exactly 11
  per game), `position`, `minutes_played`. Unused subs are included with 0 minutes.
  Lineups carry `game` (a label), not `game_id`; join to the schedule on `game`.
- `position` can list several positions ("CM,DM"), with the starting position first.
- **Detailed positions are given to starters only.** Starters get CB/LB/RB/DM/CM/AM/LM/RM/GK
  (or FW). Every substitute gets a broad DF/MF/FW. Unused subs have a NULL position.
- Date link verified: all 34 regular-season games match exactly one ASA game on local
  date, and per-game counts of players with minutes agree with ASA in all 34 games.
- FBref lists 37 Seattle squad players; ASA has 32. The 5 extra were on the bench but
  never played, so they have no ASA `player_id` and can't affect any metric.
- **FBref minutes are capped at 90; ASA minutes include stoppage time (up to 112).**
  Decide which source defines minutes before applying the >= 45 threshold.
- 2026 Seattle: 35 games (34 "Regular Season" + 1 "Wild Card Round"). 14–17 players
  per game, the same as ASA.

## Data findings: 2024–2025 (verified in Phase 6, `07_explore_seasons.ipynb`)

- ASA: 34 regular-season games per season (plus playoffs: 4 in 2024, 3 in 2025, 1 in
  2026), all `FullTime`. 13–17 players per game (13 = only two subs used).
- FBref: same team name ("Seattle Sounders") every season; 34 "Regular Season" games with
  match reports; lineups have the same columns and 11 starters. Playoff round names vary
  by season ("Round One", "Wild Card Round"); staging keeps only "Regular Season".
- ASA game xG (`get_game_xgoals`): one row per game, no team filter (query by game_id).
  Home/away columns only: staging turns them into for/against, as for goals.
  `home_xpoints`/`away_xpoints` are expected points; **xPoints per game is the xG outcome**
  (decided 2026-12-20) because it is on the same scale as PPG. xGD as the outcome was
  checked and set aside (2026-12-26): it correlates 0.98 with xPoints per match and gives
  the same ridge rankings (0.95), so results stay in points; no xG for/against breakdown. `team_xgoals` and
  `player_xgoals` differ slightly; check ASA's definitions before using either.
- ASA's API can be slow: the client's 30 s timeout failed on 2026-12-20, so ingest uses
  `config.ASA_REQUEST_TIMEOUT` (120 s).
- Re-ingested 2026 ASA files match the v1.0 files exactly, apart from column order.
- After the Phase 6 rebuild, every 2026 mart row matches v1.0 (matches, 535 appearances,
  stints, positions, names).
- New name mismatches (overrides added, each confirmed by identical games played):
  João Paulo / João Paulo Mior, Nathan / Nathan Cardoso, Josh / Joshua Atencio.
- **Suspended match, 2024-04-30 at Philadelphia:** the completion of the Mar 9 match
  suspended by rain. Xavier Arreaga, traded Apr 23, is still in both sources: ASA gives
  him 6 minutes, FBref lists him on the bench with 0 minutes and no position. (An earlier
  guess, a stoppage-time sub, was wrong.) ASA defines appearances, so he counts as
  appearing; he didn't start, so the primary metric is unaffected. The tests allow an
  appearance with 0 FBref minutes and no position for this reason.
- Point totals from ASA match the official standings: 2024 57 (51 GF, 35 GA),
  2025 55 (58 GF, 48 GA; GA confirmed only indirectly, see config.py).
- Roster stints for 2024–2025 researched 2026-12-20 (20 rows, sources in the CSV).
  Defiance players who later signed start their stint at the first squad (Minoungou
  2024, De Rosario 2025), following Kingston 2026.
- **Open question (v1.0):** Antino Lopez signed a first-team contract on 2026-03-17
  (https://www.sounderatheart.com/2026/03/antino-lopez-signs-first-team-contract/), but
  the 2026 CSV row gives him the full season. Changing it would change v1.0 results;
  undecided.

## Build steps
 
Work through these phases in order. Finish and verify each phase before starting the next.
 
### Phase 0: Setup
1. Create the folder structure, `.gitignore` (data/raw, *.duckdb, .venv), `git init`.
2. Create `.venv` and install: duckdb, pandas, pyarrow, matplotlib, itscalledsoccer,
   soccerdata, pytest. Freeze to `requirements.txt`.
3. Write `config.py` with SEASON, TEAM_NAME, LEAGUE="mls", regular-count defaults, and paths.
### Phase 1: Ingest (raw)
1. `src/ingest/asa.py`: get Seattle's team ID, then pull the 2026 regular-season games,
   the players, and player stats split by game (minutes per player per match).
   Save each as Parquet in `data/raw/asa/`.
2. Look at what the ASA per-game data contains before building on it. Confirm whether
   a "started" flag exists. If not, FBref supplies it. **Result: it does not exist**
   (see "Data findings"), so FBref is required for starts.
3. `src/ingest/fbref.py`: pull Sounders 2026 MLS match logs (Start, Pos, Min) via
   soccerdata. Cache locally, and request slowly to respect FBref's rate limits.
   Save to `data/raw/fbref/`.
4. Make ingestion idempotent: re-running should not duplicate data.
### Phase 2: Load and model (warehouse)
1. `src/load.py`: create the DuckDB file and load Parquet into the `raw` schema.
2. Write staging SQL: filter to Seattle and the MLS regular season, standardize names
   and types, and compute team_points from the score.
3. Build the player ID map (FBref ↔ ASA) with fuzzy name matching, plus manual
   overrides in `data/manual/player_id_overrides.csv`.
4. Build roster stints (`staging.stg_roster_stints`). **Default: the whole season**,
   unless `data/manual/roster_stints.csv` says otherwise. Each CSV row has a `source`
   and a `reason`.
   - **Changed from the original spec** (first to last matchday squad). The data shows
     matchday squads, not the roster. An injured player isn't in the squad, so the old
     default dropped injury absences at the edges of a stint, although absences count
     as "missed" whatever the reason.
   - **Candidates to research:** players whose first squad is after match 3 or whose last
     squad is before match 32.
   - **CSV `stint_type`:**
     - `joined` / `left`: transfer or loan date.
     - `call_up`: second-team or short-term call-ups; stint = first to last squad.
     - `full_season_checked`: researched; injured but on the roster.
   - Dates are always filled in the stint, not NULL. Missing CSV dates mean season start
     or end, which keeps `BETWEEN` joins simple.
5. Build the four mart tables.
### Phase 3: Data quality tests
`tests/test_data_quality.py` must check:
- exactly 34 matches in dim_match
- 11 starters per match
- team_points ∈ {0, 1, 3} and consistent with goals_for/goals_against
- season points total matches the official final standings
- no appearance outside the player's roster stint
- no player_id in fact_appearance missing from dim_player
- minutes between 0 and ~130
### Phase 4: Analysis
1. `analysis/metrics.py`: SQL/pandas functions for eligible matches, on/off PPG,
   replacement PPG, and PPG above replacement (points and goal difference).
2. `analysis/uncertainty.py`: match-level bootstrap returning point estimates and intervals.
3. Sensitivity runs: the two "played" definitions (started, minutes >= 45); regular cutoffs ±1 per position;
   fine position groups (`position_group_fine`) instead of the 4 broad groups.
4. Diagnostics: co-appearance matrix, home/away split of absences.
### Phase 5: Outputs
1. Dot plot: one row per player, point = PPG difference, line = 90% interval, sorted,
   small-sample players visually flagged. One plot per metric.
2. Summary table CSV in `outputs/tables/`.
3. README write-up: question, data sources, method, results, caveats, next steps.
### Phase 6: Multiple seasons (2024–2026)
Division of work: Claude writes the mechanical parts (folder layout, loops, test
parametrization); the user writes the SQL logic and the analysis.
0. Branch `multi-season`; update Scope (done 2026-12-20).
1. Check the older seasons before building on them: 34 regular-season matches each in
   ASA and FBref, lineups parse, FBref team name, formation per season (the regular
   counts come from 2026), and ASA game-level xG. Stop on any contradiction.
2. Ingest: loop over `SEASONS`; one folder per season (`data/raw/asa/season=2026/...`) so
   DuckDB's hive partitioning supplies the `season` column. Re-ingest 2026 into the new
   layout, then remove the old flat files. Add game-level xG.
3. Warehouse: `season` through staging and marts. `dim_match.match_number` restarts at 1
   each season. New mart `player_season` (player_id, season, primary_position,
   position_group, position_group_fine); `dim_player` keeps only stable fields.
4. Manual data: roster stints for 2024–2025 (`season` column added to the CSV), new ID
   overrides, official standings per season in `config.py`.
5. Tests: parametrize every check by season. Regression test: 2026 marts unchanged
   from v1.0.
6. Analysis code: season-aware grid; regulars and pools per season; within-season
   pooling; bootstrap resampling matches within each season. Running 2026 alone must
   reproduce the v1.0 README (e.g. Cristian Roldan 0.92 [0.17, 1.61]). (Done 2026-12-20,
   reproduction verified.)
7. Analyses: per-season runs and year-to-year persistence; within-season pooled
   headline numbers; xPoints as an outcome (xGD set aside); then ridge plus-minus with
   opponent strength. (Done 2026-12-26: notebooks 08 and 09, figures
   `ridge_xpoints.png` and `onoff_vs_ridge_xpoints.png`.)
8. README multi-season section, then merge `multi-season` into `main`.
### Stretch goals
- On-pitch plus-minus using goal times and substitution times (minute-level)
- ~~Ridge-regression adjusted plus-minus~~ (done in Phase 6)
- ~~Opponent-strength adjustment~~ (done in Phase 6, as a ridge control)
- Replacement as one pooled ridge column (players under ~10 starts), so each regular's
  coefficient reads as value above replacement with teammates held fixed
- League-wide ridge on xPoints (all MLS teams), compared with ASA's Goals Added
- Migrate the SQL layer to dbt-duckdb
## Conventions
 
- All transformations live in SQL (staging/marts); Python handles ingestion, analysis
  and plotting only.
- Never edit files in `data/raw/`. Corrections go in `data/manual/` and are applied
  in staging.
- Every hand-made decision (thresholds, overrides, roster dates) is recorded in
  `config.py` or `data/manual/` along with its reason.
- Keep functions small and testable. Use type hints. Use parameterized SQL, never
  string-formatted SQL.
- Run `pytest` before any analysis output is regenerated.
## How to work with me (the user)
 
- I'm building data science skills with this project. Explain *why* each design
  choice is made, not just what the code does.
- Work one phase at a time. At the end of each phase, summarize what was built, show
  a quick sanity check of the data, and wait for my go-ahead before continuing.
- Prefer clear, readable code over clever code. Comment the non-obvious parts.
- If the data contradicts an assumption in this file (e.g., ASA lacks a field),
  stop and tell me rather than silently working around it. Then update this file.
 