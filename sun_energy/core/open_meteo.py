# -*- coding: utf-8 -*-
import json
import urllib.error
import urllib.parse

import numpy as np

from .cache_db import MeteoCache
from .http_utils import DEFAULT_MAX_RETRIES, USER_AGENT, http_get_bytes

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def fetch_open_meteo_best_match(
    lat,
    lon,
    start_date,
    end_date,
    cache_db_path=None,
    use_cache=True,
    is_canceled_cb=None,
    log_cb=None,
):
    """
    Pobiera godzinowe GHI, DNI, DHI w UTC z Open-Meteo Archive API (models=best_match)
    z automatycznym ponawianiem połączenia (5 prób) i lokalnym buforowaniem SQLite.
    Zwraca: (times, ghi, dni, dhi, from_cache)
    """
    cache = MeteoCache(cache_db_path) if (cache_db_path and use_cache) else None
    payload = None
    from_cache = False

    if cache is not None:
        try:
            payload = cache.get(lat, lon, start_date, end_date, model="best_match")
            if payload is not None:
                from_cache = True
                if log_cb:
                    log_cb("Wczytano dane atmosferyczne Open-Meteo (best_match) z lokalnego cache.")
        except Exception:
            payload = None

    if payload is None:
        params = urllib.parse.urlencode(
            {
                "latitude": f"{lat:.5f}",
                "longitude": f"{lon:.5f}",
                "start_date": start_date,
                "end_date": end_date,
                "hourly": "shortwave_radiation,direct_normal_irradiance,diffuse_radiation",
                "models": "best_match",
                "timezone": "UTC",
            }
        )
        url = f"{OPEN_METEO_ARCHIVE_URL}?{params}"

        try:
            raw_bytes = http_get_bytes(
                url,
                timeout=45,
                max_retries=DEFAULT_MAX_RETRIES,
                action_label="Open-Meteo API",
                is_canceled_cb=is_canceled_cb,
                log_cb=log_cb,
            )
            payload = json.loads(raw_bytes.decode("utf-8"))
        except urllib.error.HTTPError as err:
            body = ""
            try:
                body = err.read().decode("utf-8", errors="replace")
            except (OSError, ValueError):
                body = ""
            raise RuntimeError(
                f"Błąd Open-Meteo API (HTTP {err.code}). "
                f"Sprawdź zakres dat (Archive API wymaga dat archiwalnych z ok. 5-dniowym opóźnieniem). "
                f"Szczegóły: {body[:300]}"
            )
        except RuntimeError:
            raise
        except Exception as err:
            raise RuntimeError(f"Nie udało się przetworzyć odpowiedzi Open-Meteo API: {err}")

        if "hourly" not in payload or "time" not in payload["hourly"]:
            raise RuntimeError(f"Nieprawidłowa odpowiedź Open-Meteo API: {str(payload)[:300]}")

        if cache is not None:
            try:
                cache.set(lat, lon, start_date, end_date, payload, model="best_match")
            except Exception as cache_err:
                if log_cb:
                    log_cb(f"Open-Meteo cache write skipped: {cache_err}")

    hourly = payload["hourly"]
    times = hourly["time"]
    ghi = np.array(
        [0.0 if v is None else float(v) for v in hourly["shortwave_radiation"]],
        dtype=np.float32,
    )
    dni = np.array(
        [0.0 if v is None else float(v) for v in hourly["direct_normal_irradiance"]],
        dtype=np.float32,
    )
    dhi = np.array(
        [0.0 if v is None else float(v) for v in hourly["diffuse_radiation"]],
        dtype=np.float32,
    )

    if log_cb:
        src_txt = "cache" if from_cache else "API"
        log_cb(
            f"Open-Meteo ({src_txt}): {len(times)} godz. dla ({lat:.4f}N, {lon:.4f}E), "
            f"suma GHI = {float(ghi.sum()) / 1000.0:.2f} kWh/m2."
        )

    return times, ghi, dni, dhi, from_cache
