# -*- coding: utf-8 -*-
import datetime as dt
import json
import os
import sqlite3


class MeteoCache:
    """Lokalny cache SQLite dla danych Open-Meteo."""

    def __init__(self, db_path):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS open_meteo_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def make_key(lat, lon, start_date, end_date, model="best_match"):
        return f"{round(lat, 3):.3f}|{round(lon, 3):.3f}|{start_date}|{end_date}|{model}"

    def get(self, lat, lon, start_date, end_date, model="best_match"):
        key = self.make_key(lat, lon, start_date, end_date, model)
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM open_meteo_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def set(self, lat, lon, start_date, end_date, payload, model="best_match"):
        key = self.make_key(lat, lon, start_date, end_date, model)
        now_iso = dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO open_meteo_cache (cache_key, payload_json, fetched_at)
                VALUES (?, ?, ?)
                """,
                (key, json.dumps(payload), now_iso),
            )
            conn.commit()
