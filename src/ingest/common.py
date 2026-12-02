"""Helpers shared by the ingest scripts."""

from pathlib import Path

import pandas as pd


def save_parquet(df: pd.DataFrame, directory: Path, name: str) -> Path:
    """Write df to <directory>/<name>.parquet, replacing any previous file.

    Overwriting the whole file (never appending) is what makes re-runs idempotent.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.parquet"
    df.to_parquet(path, index=False)  # the pandas row index is not data
    return path