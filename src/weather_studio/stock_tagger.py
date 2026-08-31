"""Envato stock asset metadata skeleton (spec section 11).

No automated downloading: the PD drops pre-licensed video files into a stock/
folder by hand, and this module's job is only to (1) discover them, (2)
register a placeholder row per file in SQLite so the rest of the pipeline has
something stable to query against, and (3) define where Gemini-based tagging
plugs in later. Actual Gemini analysis is explicitly out of scope for POC 01
(`analyze_with_gemini` is a stub that raises NotImplementedError) - see the
task brief, item 3.

Metadata schema mirrors spec section 11's example tag block:
    LOCATION / WEATHER / TIME / SHOT / MOOD / PEOPLE / TRAVEL_SCORE
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filepath TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    location TEXT,
    weather TEXT,
    time_of_day TEXT,
    shot_type TEXT,
    mood TEXT,
    has_people INTEGER,
    travel_score INTEGER,
    analyzed INTEGER NOT NULL DEFAULT 0,
    analysis_notes TEXT,
    analyzed_at TEXT
);
"""


def get_connection(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(_SCHEMA)
    conn.commit()
    return conn


def scan_stock_folder(stock_dir: Path, db_path: Path) -> list[dict]:
    """Register any new video files found in `stock_dir`. Idempotent: files
    already registered (matched by absolute filepath) are left untouched."""
    stock_dir = Path(stock_dir)
    stock_dir.mkdir(parents=True, exist_ok=True)

    conn = get_connection(db_path)
    try:
        newly_registered = []
        for file in sorted(stock_dir.iterdir()):
            if not file.is_file() or file.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            filepath = str(file.resolve())
            existing = conn.execute("SELECT id FROM stock_assets WHERE filepath = ?", (filepath,)).fetchone()
            if existing:
                continue
            conn.execute(
                "INSERT INTO stock_assets (filepath, filename) VALUES (?, ?)",
                (filepath, file.name),
            )
            newly_registered.append({"filepath": filepath, "filename": file.name})
        conn.commit()
        return newly_registered
    finally:
        conn.close()


def analyze_with_gemini(asset_id: int, db_path: Path) -> None:
    """Placeholder for the next-phase Gemini analysis/tagging integration.

    Deliberately unimplemented for POC 01 (task brief item 3: "실제 Gemini
    분석 연동은 다음 단계에서"). Wiring this up means: send the asset's video
    (or sampled frames) to Gemini, parse the LOCATION/WEATHER/TIME/SHOT/MOOD/
    PEOPLE/TRAVEL_SCORE block from spec section 11, then call
    `update_asset_metadata` below with the results.
    """
    raise NotImplementedError("Gemini-based asset analysis is planned for the next phase, not POC 01.")


def update_asset_metadata(
    asset_id: int,
    db_path: Path,
    *,
    location: str | None = None,
    weather: str | None = None,
    time_of_day: str | None = None,
    shot_type: str | None = None,
    mood: str | None = None,
    has_people: bool | None = None,
    travel_score: int | None = None,
    analysis_notes: str | None = None,
) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            UPDATE stock_assets
            SET location = ?, weather = ?, time_of_day = ?, shot_type = ?, mood = ?,
                has_people = ?, travel_score = ?, analysis_notes = ?,
                analyzed = 1, analyzed_at = datetime('now')
            WHERE id = ?
            """,
            (location, weather, time_of_day, shot_type, mood,
             None if has_people is None else int(has_people), travel_score, analysis_notes, asset_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_matching_assets(
    db_path: Path,
    *,
    weather: str | None = None,
    location: str | None = None,
    min_travel_score: int | None = None,
) -> list[dict]:
    """Query analyzed assets for shotlist matching. Unanalyzed rows (the only
    kind POC 01 can produce, since Gemini tagging isn't wired up yet) are
    excluded by design - matching against placeholder metadata would be
    meaningless."""
    conn = get_connection(db_path)
    try:
        clauses = ["analyzed = 1"]
        params: list = []
        if weather:
            clauses.append("weather = ?")
            params.append(weather)
        if location:
            clauses.append("location = ?")
            params.append(location)
        if min_travel_score is not None:
            clauses.append("travel_score >= ?")
            params.append(min_travel_score)
        query = f"SELECT * FROM stock_assets WHERE {' AND '.join(clauses)} ORDER BY travel_score DESC"
        cursor = conn.execute(query, params)
        columns = [c[0] for c in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    finally:
        conn.close()
