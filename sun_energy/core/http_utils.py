# -*- coding: utf-8 -*-
import http.client
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "SunEnergy-QGIS-Plugin/1.2.5"
DEFAULT_MAX_RETRIES = 5
RETRY_WAIT_SECONDS = (2, 4, 6, 10)  # opóźnienia między próbami 1->2, 2->3, 3->4, 4->5
TRANSIENT_HTTP_CODES = (408, 429, 500, 502, 503, 504)


_HTTP_OPENER = urllib.request.build_opener(
    urllib.request.HTTPHandler(),
    urllib.request.HTTPSHandler(),
)


def _open_http_request(req, timeout):
    scheme = urllib.parse.urlparse(req.full_url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {scheme}")
    return _HTTP_OPENER.open(req, timeout=timeout)


def sleep_cancelable(seconds, is_canceled_cb=None):
    """Odlicza czas oczekiwania w krótkich krokach, reagując natychmiast na anulowanie zadania."""
    deadline = time.monotonic() + float(seconds)
    while time.monotonic() < deadline:
        if is_canceled_cb and is_canceled_cb():
            return False
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    return True


def http_get_bytes(
    url,
    timeout=30,
    max_retries=DEFAULT_MAX_RETRIES,
    action_label="HTTP",
    method="GET",
    is_canceled_cb=None,
    log_cb=None,
    retry_http_codes=TRANSIENT_HTTP_CODES,
):
    """
    Wykonuje żądanie HTTP z automatycznym ponawianiem (domyślnie 5 prób),
    nagłówkiem Connection: close oraz szczegółowymi komunikatami (connection -> close -> wait -> failure).
    Błędy HTTP inne niż przejściowe (np. 400, 401, 403, 404) są przekazywane natychmiast bez ponawiania.
    """
    last_err = None

    for attempt in range(1, max_retries + 1):
        if is_canceled_cb and is_canceled_cb():
            raise RuntimeError(f"[{action_label}] Operacja anulowana przez użytkownika.")

        if log_cb:
            log_cb(
                f"[{action_label}] Próba {attempt}/{max_retries} (connection): "
                f"łączenie z serwerem (timeout={timeout}s)..."
            )

        req = urllib.request.Request(
            url,
            method=method,
            headers={
                "User-Agent": USER_AGENT,
                "Connection": "close",
            },
        )

        try:
            with _open_http_request(req, timeout=timeout) as resp:
                data = resp.read() if method != "HEAD" else b""
            if log_cb:
                size_info = f"{len(data) / 1024:.1f} KB" if method != "HEAD" else "HEAD OK"
                log_cb(
                    f"[{action_label}] Połączenie OK ({size_info}) – zamykanie połączenia (close)."
                )
            return data

        except urllib.error.HTTPError as err:
            if err.code not in retry_http_codes:
                if log_cb:
                    log_cb(
                        f"[{action_label}] Serwer zwrócił HTTP {err.code} (close) – "
                        f"brak ponowienia dla tego kodu błędu."
                    )
                raise
            last_err = err

        except (
            http.client.RemoteDisconnected,
            http.client.HTTPException,
            urllib.error.URLError,
            TimeoutError,
            OSError,
        ) as err:
            last_err = err

        if attempt < max_retries:
            wait_s = RETRY_WAIT_SECONDS[min(attempt - 1, len(RETRY_WAIT_SECONDS) - 1)]
            if log_cb:
                log_cb(
                    f"[{action_label}] Próba {attempt}/{max_retries} nieudana: {last_err} | "
                    f"zamykanie sesji (close) -> oczekiwanie {wait_s} s przed kolejną próbą (wait)..."
                )
            if not sleep_cancelable(wait_s, is_canceled_cb=is_canceled_cb):
                raise RuntimeError(
                    f"[{action_label}] Operacja anulowana przez użytkownika podczas oczekiwania (wait)."
                )
        else:
            if log_cb:
                log_cb(
                    f"[{action_label}] Niepowodzenie po {max_retries} próbach (close). "
                    f"Ostatni błąd: {last_err}"
                )

    raise RuntimeError(
        f"Nie udało się połączyć z usługą ({action_label}) po {max_retries} próbach. "
        f"Ostatni błąd sieciowy: {last_err}. "
        f"Sprawdź połączenie z internetem lub spróbuj ponownie za kilka minut."
    )


def http_download_file(
    url,
    dest_path,
    timeout=90,
    max_retries=DEFAULT_MAX_RETRIES,
    action_label="HTTP Download",
    is_canceled_cb=None,
    log_cb=None,
    retry_http_codes=TRANSIENT_HTTP_CODES,
):
    """
    Pobiera plik strumieniowo do dest_path (przez tymczasowy plik .part) z automatycznym
    ponawianiem (5 prób) i logowaniem etapów connection -> close -> wait -> failure.
    """
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    tmp_path = dest_path + ".part"
    last_err = None

    for attempt in range(1, max_retries + 1):
        if is_canceled_cb and is_canceled_cb():
            raise RuntimeError(f"[{action_label}] Pobieranie anulowane przez użytkownika.")

        if log_cb:
            log_cb(
                f"[{action_label}] Próba {attempt}/{max_retries} (connection): "
                f"pobieranie pliku (timeout={timeout}s)..."
            )

        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Connection": "close",
            },
        )

        try:
            with _open_http_request(req, timeout=timeout) as resp, open(tmp_path, "wb") as out_f:
                shutil.copyfileobj(resp, out_f, length=65536)
            os.replace(tmp_path, dest_path)
            size_kb = os.path.getsize(dest_path) / 1024.0
            if log_cb:
                log_cb(
                    f"[{action_label}] Pobrano OK ({size_kb:.1f} KB) – zamykanie połączenia (close)."
                )
            return dest_path

        except urllib.error.HTTPError as err:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            if err.code not in retry_http_codes:
                if log_cb:
                    log_cb(
                        f"[{action_label}] Serwer zwrócił HTTP {err.code} (close) – "
                        f"brak ponowienia dla tego kodu błędu."
                    )
                raise
            last_err = err

        except (
            http.client.RemoteDisconnected,
            http.client.HTTPException,
            urllib.error.URLError,
            TimeoutError,
            OSError,
        ) as err:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            last_err = err

        if attempt < max_retries:
            wait_s = RETRY_WAIT_SECONDS[min(attempt - 1, len(RETRY_WAIT_SECONDS) - 1)]
            if log_cb:
                log_cb(
                    f"[{action_label}] Próba {attempt}/{max_retries} nieudana: {last_err} | "
                    f"zamykanie sesji (close) -> oczekiwanie {wait_s} s przed kolejną próbą (wait)..."
                )
            if not sleep_cancelable(wait_s, is_canceled_cb=is_canceled_cb):
                raise RuntimeError(
                    f"[{action_label}] Pobieranie anulowane przez użytkownika podczas oczekiwania (wait)."
                )
        else:
            if log_cb:
                log_cb(
                    f"[{action_label}] Niepowodzenie po {max_retries} próbach (close). "
                    f"Ostatni błąd: {last_err}"
                )

    raise RuntimeError(
        f"Nie udało się pobrać pliku ({action_label}) po {max_retries} próbach. "
        f"Ostatni błąd sieciowy: {last_err}."
    )


def http_head_exists(
    url,
    timeout=20,
    max_retries=DEFAULT_MAX_RETRIES,
    action_label="HTTP HEAD",
    is_canceled_cb=None,
    log_cb=None,
):
    """Sprawdza istnienie zasobu (HEAD) z ponawianiem dla błędów sieciowych / 5xx."""
    try:
        http_get_bytes(
            url,
            timeout=timeout,
            max_retries=max_retries,
            action_label=action_label,
            method="HEAD",
            is_canceled_cb=is_canceled_cb,
            log_cb=log_cb,
        )
        return True
    except urllib.error.HTTPError as err:
        if err.code == 405:
            return True
        return False
    except Exception:
        return False
