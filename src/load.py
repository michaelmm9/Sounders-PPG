"""Load the raw Parquet files into the DuckDB warehouse (data/warehouse.duckdb).

Run from the project root, after the ingest scripts:
    .\.venv\Scripts\python.exe -m src.load

Every run replaces the raw tables with the current files (CREATE OR REPLACE), so it is
idempotent: run it as often as you like.
"""

from pathlib import Path

import duckdb

import config

SCHEMAS = ("raw", "staging", "marts")

# raw table name -> source file. Names are prefixed with the source, because the raw
# schema holds both sources side by side (asa_games and fbref_schedule, etc.).
#
# Per-season files use the pattern season=*/<name>.parquet: DuckDB reads every season
# folder and turns the folder name into a `season` column (hive partitioning).
RAW_TABLES: dict[str, Path] = {
    "asa_teams": config.RAW_ASA_DIR / "teams.parquet",
    "asa_players": config.RAW_ASA_DIR / "players.parquet",
    "asa_games": config.RAW_ASA_DIR / "season=*" / "games.parquet",
    "asa_player_games": config.RAW_ASA_DIR / "season=*" / "player_games.parquet",
    "asa_game_xgoals": config.RAW_ASA_DIR / "season=*" / "game_xgoals.parquet",
    # Every MLS game, for opponent strength (Seattle's own games are the files above).
    "asa_league_games": config.RAW_ASA_DIR / "season=*" / "league_games.parquet",
    "asa_league_game_xgoals": config.RAW_ASA_DIR / "season=*" / "league_game_xgoals.parquet",
    "fbref_schedule": config.RAW_FBREF_DIR / "season=*" / "schedule.parquet",
    "fbref_lineups": config.RAW_FBREF_DIR / "season=*" / "lineups.parquet",
    # Hand-curated decisions (data/manual/) are loaded into raw too: to the warehouse they
    # are just another input, and staging/marts apply them.
    "manual_position_groups": config.MANUAL_DIR / "position_groups.csv",
    "manual_player_id_overrides": config.MANUAL_DIR / "player_id_overrides.csv",
    "manual_roster_stints": config.MANUAL_DIR / "roster_stints.csv",
}

# File extension -> DuckDB reader. header=true: the first CSV line holds column names.
READERS: dict[str, str] = {
    ".parquet": "read_parquet(?)",
    ".csv": "read_csv(?, header=true)",
}
# For season=* patterns. union_by_name=true matches columns by name, not position:
# ASA returned the same columns in a different order on different days.
PARTITIONED_READER = "read_parquet(?, hive_partitioning=true, union_by_name=true)"


def missing_files(path: Path) -> list[Path]:
    """Files the pattern should cover but that don't exist.

    For a season=* pattern that means one file per season in config.SEASONS, so a
    season that was never ingested fails loudly instead of silently dropping out.
    """
    if "season=*" not in path.parts:
        return [] if path.exists() else [path]
    expected = [
        Path(str(path).replace("season=*", f"season={season}")) for season in config.SEASONS
    ]
    return [p for p in expected if not p.exists()]


def connect() -> duckdb.DuckDBPyConnection:
    """Open (or create) the warehouse file."""
    config.WAREHOUSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(config.WAREHOUSE_PATH))


def create_schemas(con: duckdb.DuckDBPyConnection) -> None:
    for schema in SCHEMAS:
        # Schema names come from the fixed SCHEMAS tuple above, never from input.
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")


def load_table(con: duckdb.DuckDBPyConnection, table: str, path: Path) -> int:
    """Replace raw.<table> with the contents of a Parquet or CSV file; return its row count."""
    missing = missing_files(path)
    if missing:
        raise FileNotFoundError(f"Missing {[str(p) for p in missing]}. Run the ingest scripts first.")
    # Fail loudly on an unknown file type rather than guessing how to read it.
    if "season=*" in path.parts:
        reader = PARTITIONED_READER
    else:
        reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise ValueError(f"No reader for {path.suffix!r} files: {path}")
    # SQL parameters (?) can stand in for VALUES, like the file path, but not for
    # names of tables or columns. So the table name has to go into the SQL text.
    # That is safe here only because it comes from the fixed RAW_TABLES dict; the
    # check below makes sure it is a plain name (letters, digits, underscores).
    if not table.isidentifier():
        raise ValueError(f"Unsafe table name: {table!r}")
    con.execute(
        f"CREATE OR REPLACE TABLE raw.{table} AS SELECT * FROM {reader}",
        [str(path)],
    )
    return con.execute(f"SELECT count(*) FROM raw.{table}").fetchone()[0]


def run_sql_dir(con: duckdb.DuckDBPyConnection, directory: Path) -> None:
    """Run every .sql file in directory, in alphabetical order."""
    for sql_file in sorted(directory.glob("*.sql")):
        con.execute(sql_file.read_text(encoding="utf-8"))
        print(f"ran {sql_file.relative_to(config.PROJECT_ROOT)}")


def main() -> None:
    # "with" closes the connection at the end, even after an error. An open
    # connection locks the file, so other tools can't use it.
    with connect() as con:
        create_schemas(con)
        for table, path in RAW_TABLES.items():
            n_rows = load_table(con, table, path)
            print(f"raw.{table:<26} {n_rows:>5} rows")
        run_sql_dir(con, config.SQL_DIR / "staging")
        run_sql_dir(con, config.SQL_DIR / "marts")


if __name__ == "__main__":
    main()