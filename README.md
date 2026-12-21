# Sounders PPG: With vs. Without Each Player

Which Seattle Sounders players mattered most to results in the 2026 MLS regular season?
This project compares the team's **points per game (PPG)** in matches each player started
with the matches they did not start, and with the results of the "replacement-level"
players who took their place.

## Key takeaways

**About the 2026 Sounders**

1. **Cristian Roldan and Danny Musovski were the players results depended on most.**
   With either one starting, Seattle took about 0.9 more points per game than without
   them, and both 90% intervals are clear of zero. They stay near the top in every
   sensitivity run. They are also the one pair that looks like a partnership: with both
   starting, Seattle took 2.71 PPG (7 matches).
2. **The Roldans' combined absences were costly mainly because of how often they
   overlapped.** With both Roldans out, Seattle took 0.57 PPG, against 1.68 with both
   starting. They were out together in 7 matches, about twice what chance would give.
   Their individual effects roughly add up, with no special pair effect.
3. **Venue mattered as much as any player.** Seattle took 1.65 PPG at home and 1.06 away.
   Away from home, PPG stayed between 1.00 and 1.33 however many regulars were missing.
4. **Seattle never had a settled XI.** Not one match featured all 10 outfield regulars;
   most were missing 3 or 4. Results did not fall steadily as more regulars were out.
5. **For most of the squad, results don't separate players from their replacements.**
   Most midfielders' and defenders' values above replacement are within ±0.3 PPG of zero.

**About the method**

6. **Simple on/off numbers mislead in recognizable ways:** absences in one block
   (Rothrock), players who replace each other (Musovski and Joveljić), players who miss
   the same matches (the Roldans), and few absences with uniform results (Joveljić:
   3 misses, all wins). Each case is identified below.
7. **The rankings are robust; the exact values are not.** Across every alternative setup
   the player order barely changes (rank correlations 0.82–1.00), while individual values
   move by up to 0.5 PPG. "X mattered more than Y" is a safer claim than "X was worth +0.9".
8. **Going further needs a different model, not more ways of cutting the same data.**
   Pair tables on 34 matches mostly reproduce each player's overall on/off. Separating
   players who play or miss together needs more seasons or a model that estimates all
   players at once (see Next steps).

All figures describe one season (34 matches). They are associations, not causal effects.
The shared-absence analysis (takeaways 1–4) is in
`analysis/notebooks/06_shared_absences.ipynb`.

---

## 1. The question

For every player, two numbers:

1. **On/off difference:** team PPG when the player started minus team PPG when they did not
   (counting only matches while they were on the roster).
2. **PPG above replacement:** team PPG when the player started minus the PPG of the
   replacement-level starters at the same position.

The first asks "did the team do better with this player?". The second asks "did the
team do better with this player than with the people who usually fill in for them?".

## 2. Data

| Source | Accessed with | Supplies |
|---|---|---|
| [American Soccer Analysis](https://www.americansocceranalysis.com/) | `itscalledsoccer` | games, scores, players, minutes per player per game, positions |
| [FBref](https://fbref.com/) | `soccerdata` | lineups: who **started**, detailed starting position, minutes |
| Club announcements | by hand | transfer, loan and call-up dates (`data/manual/roster_stints.csv`) |

- **Scope:** Seattle Sounders FC, **2026 MLS regular season** (34 matches, 12W 10D 12L,
  46 points, 1.35 PPG). Playoffs and cup competitions are excluded.
- **Why two sources:** ASA has no "started" flag, so FBref supplies the starts. The two
  sources use different game IDs and team names, so games are linked on local date plus
  teams. All 34 matched exactly one game, and the per-game player counts agree.
- **Players:** 37 appeared in a matchday squad; 32 played at least one minute. The 5
  who never left the bench have no ASA ID and cannot affect any metric.

## 3. Pipeline

```
ASA API ─┐                         ┌─ staging (clean, filter, link sources)
         ├─ data/raw/*.parquet ──► DuckDB ─┤
FBref ───┘                         └─ marts ──► analysis (pandas) ──► figures, tables
                 data/manual/*.csv (hand-curated, with sources) ─┘
```

- **Warehouse:** DuckDB with three layers: `raw` → `staging` → `marts`. All transformations
  are SQL (`src/sql/`); Python handles only ingestion, analysis and plotting.
- **Marts:** `dim_player`, `dim_match`, `fact_appearance` (one row per player per match
  played) and `player_roster_stint` (dates a player was available to the team).
- **"Did not play" rows are never stored.** They are derived by crossing each roster stint
  with the matches inside it and left-joining appearances (the *eligibility grid*,
  830 player-match rows).
- **Hand-made decisions** (roster dates, ID fixes, position groups) live in `data/manual/`
  with a source and a reason for each row; thresholds live in `config.py` with theirs.
- **Tests:** 30 data-quality checks in `tests/test_data_quality.py`. Examples: exactly 34
  matches, exactly 11 starters per match, points consistent with the score, the season
  total equal to the official standings (46), no appearance outside a roster stint.

### Reproduce

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

.\.venv\Scripts\python.exe -m src.ingest.asa      # ASA → data/raw/asa
.\.venv\Scripts\python.exe -m src.ingest.fbref    # FBref → data/raw/fbref (slow: rate-limited)
.\.venv\Scripts\python.exe -m src.load            # raw → staging → marts
.\.venv\Scripts\python.exe -m pytest              # data-quality tests
```

Then run `analysis/notebooks/05_outputs.ipynb` top to bottom to regenerate the figures
and `outputs/tables/player_ppg_summary.csv`. Exploration and every sensitivity run are in
`04_analysis.ipynb`; the reusable code is in `analysis/metrics.py` and
`analysis/uncertainty.py`.

## 4. Method

**Eligible matches.** A player's eligible matches are those dated inside their roster stint.
By default that is the whole season; transfers, loans and short call-ups shorten it
(11 players, each with a source). Matches before a signing or after a departure count
on neither side. Injuries do **not** shorten a stint: a missed match is missed, whatever
the reason.

**"Played" = started.** The starting lineup is chosen before kickoff, so the score can't
influence it. Substitute appearances can: attackers come on when losing, defenders
when protecting a lead. Minutes ≥ 45 is used as a sensitivity check.

**On/off** = mean team points in eligible matches started − mean in eligible matches not
started.

**Replacement level.** Players are grouped by position: GK / DEF / MID / FWD, from each
player's most common FBref starting position. Within each group, the top players by
total minutes are **regulars**: 1 GK, 4 DEF, 5 MID, 1 FWD, matching the 4-2-3-1 Seattle
used in 30 of 34 matches. Everyone else is replacement level. **Replacement PPG** is
the team's average points across *every start* by a replacement-level player at that
position, pooled by start rather than averaged per player. A pool needs at least 10 starts,
otherwise the value is reported as not estimable.

**Uncertainty.** A bootstrap over **matches**: the 34 matches are resampled with replacement
2,000 times, and both sides of every difference (including the replacement pool)
are recomputed in each resample. Intervals are the 5th–95th percentiles (90%). Matches,
not players, are resampled because the match is what produces the result, and every
player in it shares that result.

**Small samples.** A player with fewer than 5 matches on either side of a comparison is
flagged and left off the plots (they stay in the CSV). For above replacement only the
player's own starts matter, so a player can be flagged on one metric and not the other.

## 5. Results

**On/off** (19 outfield players with 5+ matches on both sides):

![On/off PPG](outputs/figures/onoff_ppg.png)

**PPG above replacement** (21 outfield players with 5+ starts):

![PPG above replacement](outputs/figures/above_replacement_ppg.png)

| Player | Pos | Starts / not | On/off [90%] | Above replacement [90%] |
|---|---|---|---|---|
| Cristian Roldan | MID | 23 / 11 | **+0.92** [+0.17, +1.61] | +0.31 [−0.02, +0.65] |
| Danny Musovski | FWD | 13 / 21 | **+0.92** [+0.19, +1.63] | **+0.81** [+0.04, +1.54] |
| Alex Roldan | DEF | 23 / 11 | +0.66 [−0.14, +1.43] | +0.28 [−0.15, +0.72] |
| Jackson Ragen | DEF | 24 / 10 | +0.50 [−0.16, +1.13] | +0.22 [−0.15, +0.61] |
| Peter Kingston | MID | 10 / 21 | −0.58 [−1.30, +0.19] | **−0.44** [−0.90, −0.01] |
| Paul Rothrock | MID | 19 / 15 | **−0.80** [−1.48, −0.10] | −0.34 [−0.69, +0.01] |

Bold: 90% interval excludes zero. All 32 players are in
[`outputs/tables/player_ppg_summary.csv`](outputs/tables/player_ppg_summary.csv).

**What stands out**

- **The Roldans and Musovski** are positive on both metrics and in every sensitivity run
  below.
- **Above-replacement values are smaller and tighter than on/off for MID and DEF.**
  Replacement PPG is an average over many starts (68 MID, 32 DEF), so it moves less
  than a player's own "without" PPG. Replacement-level midfielders and defenders also
  mostly start *alongside* the regulars rather than instead of them, so the comparison
  is less sharp than its name suggests.
- **Rothrock's negative on/off** rests mostly on one run: he started none of the last 11
  matches (24–34), which make up 11 of his 15 non-starts. Whatever else changed in those
  weeks (form, opponents, other absences) is credited to him.
- **Albert Rusnák's negative on/off (−0.58)** comes from away matches (−1.23); at home it
  is slightly positive (+0.17). With only 6 absences, a few away results drive it.
- **Dejan Joveljić** is the clearest example of a misleading number. His on/off is −1.91
  with a narrow interval, but he missed only 3 eligible matches and Seattle won all three
  (with Musovski starting). The bootstrap cannot create variation the data doesn't
  contain, so the interval looks precise but isn't. He is flagged, and off the on/off
  plot. Above replacement he is −0.02, essentially level with the FWD pool, which is
  mostly his own starts.

## 6. Sensitivity

Each alternative setup is compared with the primary one by **rank correlation** across
players: does it put players in the same order?

| Change | Rank correlation with primary | Notes |
|---|---|---|
| "Played" = minutes ≥ 45 instead of started | on/off 0.85, above repl 0.87 | same top and bottom players |
| Regulars per position −1 | 0.96 | values move by ≤ 0.12 |
| Regulars per position +1 | 0.97 | values move by ≤ 0.15 |
| Regulars ranked by minutes per eligible match | 0.89 | only FWD changes: Joveljić becomes the regular, and every forward's value drops by 0.54 |
| Fine positions (CB/FB/DM-CM/AM-wide/ST) | 0.94 | the FB pool has 1 start, so full-backs are not estimable |
| Replacement pool excludes the player (leave-one-out) | 1.00 | |
| Goal difference per match instead of points | on/off 0.82, above repl 0.82 | Ragen and Nouhou turn slightly negative |
| Home/away adjusted on/off | — | values move by ≤ 0.15, except Hawkins (+0.22) and De Rosario (+0.75, one home start) |

The conclusions hold under every reasonable setting. The **FWD** values are the exception:
they depend on who counts as the regular, because the forward group is two players
splitting one position for half a season.

## 7. Caveats

- **Small samples.** 34 matches is one season. A player who misses 10 matches is judged
  on those 10 results, so intervals are wide, typically ±0.7 PPG for on/off.
  `n_started` and `n_not_started` are reported for every player.
- **Multiple comparisons.** With 19 players and 90% intervals, about 2 intervals would
  exclude zero by chance even if no player mattered. We see 3 (on/off) and 2 (above
  replacement). So the result is "these few are the most likely to be real", not
  "these few are proven".
- **Collinearity.** Players who miss the same matches share the credit. The Roldans missed
  7 matches together, against 3.6 expected by chance. Without Cristian alone, Seattle
  took 1.00 PPG; without Alex alone, 1.50; without both, 0.57. The data can't fully
  separate them. Players who *replace* each other (Musovski and Joveljić) produce
  mirror-image estimates.
- **Absences are not random.** Rotation, injuries, fixture congestion and opponent
  strength all affect who starts. Seattle took 1.65 PPG at home and 1.06 away, so a
  player whose absences fall mostly away looks better than they are. The home/away
  adjustment above checks this. Opponent strength is not adjusted for.
- **Goalkeeper.** Andrew Thomas started all 34 matches, so there is no "without" side and
  no replacement pool. He is reported separately.
- **Descriptive, not causal.** These are associations between lineups and results in one
  season, not estimates of what would happen if a player were removed.

## 8. Next steps

- **Minute-level plus-minus:** use goal and substitution times to credit only the
  minutes each player was on the pitch.
- **Regularized adjusted plus-minus:** a ridge regression with all players entered at once,
  to separate players who usually play together (the Roldans).
- **Opponent strength:** adjust each result for the opponent's season PPG or xG.
- **Shared absences (2026 had many injuries):**
  - *Who missed matches together, and how did that affect results?* For each pair of
    regulars, team PPG in four cells (both started / only A / only B / neither). The key
    figure is the interaction: is losing both worse than losing each separately would add up to?
  - *How much did the absences hurt overall?* Team PPG by the number of regulars
    missing (0, 1, 2, 3+), which uses all 34 matches at once.
  - *In matches where player A started, whose absence was associated with the largest
    drop in team PPG?* A conditional on/off matrix (rows = A started, columns = B absent).
    It leads to a broader question: *whose value depends on whom they play with?* That is,
    which pairs are partnerships and which are interchangeable.
  - Cells get small quickly (only 8 matches separate the two Roldans), so these would
    report n per cell and bootstrap intervals, and be read as descriptive. Separating
    injuries from rotation would need an injury list added in `data/manual/`.
- **More seasons:** pooling 2024–2026 would roughly triple the sample for players who stayed.
- **dbt:** move the SQL layer to `dbt-duckdb` for lineage, documentation and built-in tests.
