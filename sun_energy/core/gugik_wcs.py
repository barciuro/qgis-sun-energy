# -*- coding: utf-8 -*-
import math
import os
import tempfile
import urllib.parse
import logging
from qgis.PyQt.QtXml import QDomDocument

from .http_utils import DEFAULT_MAX_RETRIES, USER_AGENT, http_get_bytes

try:
    from osgeo import gdal
    gdal.UseExceptions()
except ImportError:
    gdal = None

GUGIK_WCS_URLS = {
    "NMPT": "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMPT/GRID1/WCS/DigitalSurfaceModel",
    "NMT": "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMT/GRID1/WCS/DigitalTerrainModelFormatTIFF",
}

MAX_TILE_PIXELS = 1500


def _parse_dom(xml_bytes):
    doc = QDomDocument()
    res = doc.setContent(xml_bytes)
    ok = res[0] if isinstance(res, tuple) else bool(res)
    return doc if ok else None


def _iter_elements(node):
    child = node.firstChild()
    while not child.isNull():
        if child.isElement():
            el = child.toElement()
            yield el
            yield from _iter_elements(el)
        child = child.nextSibling()


def _local_tag(el):
    return el.tagName().split(":")[-1]


def discover_wcs_coverage(base_url, is_canceled_cb=None, log_cb=None):
    """Pobiera GetCapabilities (WCS 1.0.0) z retry (5 prób) i wybiera aktywną nazwę pokrycia."""
    params = urllib.parse.urlencode(
        {
            "SERVICE": "WCS",
            "VERSION": "1.0.0",
            "REQUEST": "GetCapabilities",
        }
    )
    url = f"{base_url}?{params}"
    xml_data = http_get_bytes(
        url,
        timeout=30,
        max_retries=DEFAULT_MAX_RETRIES,
        action_label="GUGiK GetCapabilities",
        is_canceled_cb=is_canceled_cb,
        log_cb=log_cb,
    )

    doc = _parse_dom(xml_data)
    if doc is None:
        raise RuntimeError(f"Nieprawidłowy XML w GetCapabilities dla {base_url}")
    names = []
    for elem in _iter_elements(doc.documentElement()):
        if _local_tag(elem) == "CoverageOfferingBrief":
            child = elem.firstChildElement()
            while not child.isNull():
                if _local_tag(child) == "name":
                    txt = child.text().strip()
                    if txt:
                        names.append(txt)
                child = child.nextSiblingElement()

    if not names:
        raise RuntimeError(f"Nie znaleziono pokryć w GetCapabilities dla {base_url}")

    for name in names:
        if "EVRF2007" in name.upper():
            return name
    return names[0]


def parse_describe_coverage_formats(xml_bytes):
    """
    Parsuje odpowiedź WCS 1.0.0 DescribeCoverage i zwraca uporządkowaną listę obsługiwanych formatów
    GeoTIFF/TIFF, z priorytetem dla nativeFormat i formatów numerycznych (GeoTIFF/Float32) przed image/tiff.
    """
    doc = _parse_dom(xml_bytes)
    if doc is None:
        return []
    native_fmt = None
    formats = []

    for elem in _iter_elements(doc.documentElement()):
        tag = _local_tag(elem)
        if tag == "supportedFormats":
            nf = elem.attribute("nativeFormat").strip()
            if nf:
                native_fmt = nf
            child = elem.firstChildElement()
            while not child.isNull():
                if _local_tag(child) == "formats":
                    val = child.text().strip()
                    if val and val not in formats:
                        formats.append(val)
                child = child.nextSiblingElement()

    def _priority(fmt):
        fl = fmt.lower()
        if any(bad in fl for bad in ("png", "jpeg", "jpg", "gif", "bmp")):
            return 999
        score = 50
        if "float" in fl or "32" in fl:
            score = 5
        elif fl == "geotiff":
            score = 10
        elif "geotiff" in fl or fl == "gtiff":
            score = 15
        elif "tiff" in fl and fl != "image/tiff":
            score = 20
        elif fl == "image/tiff":
            score = 40
        elif "aaigrid" in fl or "asc" in fl:
            score = 60
        if native_fmt and fmt == native_fmt and score < 40:
            score -= 2
        return score

    candidates = [f for f in formats if _priority(f) < 900]
    if native_fmt and _priority(native_fmt) < 900 and native_fmt not in candidates:
        candidates.insert(0, native_fmt)

    candidates.sort(key=_priority)
    return candidates


def discover_wcs_formats(base_url, coverage_name, is_canceled_cb=None, log_cb=None):
    """Odpytuje DescribeCoverage (z retry) i buduje listę formatów do przetestowania."""
    discovered = []
    try:
        params = urllib.parse.urlencode(
            {
                "SERVICE": "WCS",
                "VERSION": "1.0.0",
                "REQUEST": "DescribeCoverage",
                "COVERAGE": coverage_name,
            }
        )
        url = f"{base_url}?{params}"
        xml_bytes = http_get_bytes(
            url,
            timeout=30,
            max_retries=DEFAULT_MAX_RETRIES,
            action_label="GUGiK DescribeCoverage",
            is_canceled_cb=is_canceled_cb,
            log_cb=log_cb,
        )
        discovered = parse_describe_coverage_formats(xml_bytes)
    except Exception as err:
        if is_canceled_cb and is_canceled_cb():
            raise
        if log_cb:
            log_cb(
                f"[GUGiK DescribeCoverage] Pominięto wykrywanie formatów ({err}) – używam listy domyślnej."
            )
        discovered = []

    defaults = ["GeoTIFF", "GTiff", "GeoTIFF_FLOAT", "TIFF", "image/tiff;bits=32", "image/tiff"]
    ordered = []
    for fmt in discovered + defaults:
        if fmt not in ordered:
            ordered.append(fmt)
    return ordered


def _extract_tiff_payload(data):
    """Wyciąga surowe bajty TIFF (obsługuje również odpowiedź multipart/related z WCS 2.0.1)."""
    if not data or len(data) < 8:
        return None
    if data[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return data
    for sig in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        pos = data.find(sig)
        if pos != -1:
            return data[pos:]
    return None


def _inspect_raster_bytes(raw_bytes):
    """
    Sprawdza przez GDAL (/vsimem/) czy pobrane dane to poprawny raster oraz zwraca (ok, is_byte, dtype_name).
    Odrzuca 8-bitowe rastry Byte (0..255), które obcinają wysokości powyżej 255 m n.p.m.!
    """
    if gdal is None:
        return True, False, "unknown"

    vsi_name = f"/vsimem/sun_energy_probe_{os.getpid()}.bin"
    gdal.FileFromMemBuffer(vsi_name, raw_bytes)
    try:
        ds = gdal.Open(vsi_name, gdal.GA_ReadOnly)
        if ds is None or ds.RasterCount < 1:
            return False, False, "invalid"
        band = ds.GetRasterBand(1)
        dtype = band.DataType
        dtype_name = gdal.GetDataTypeName(dtype)
        is_byte = dtype == gdal.GDT_Byte
        ds = None
        return True, is_byte, dtype_name
    except Exception:
        return False, False, "error"
    finally:
        try:
            gdal.Unlink(vsi_name)
        except Exception as unlink_err:
            logging.getLogger(__name__).debug("GDAL Unlink failed: %s", unlink_err)


def _download_single_wcs_tile(
    base_url,
    coverage_name,
    bbox_2180,
    resolution_m,
    out_tif_path,
    candidate_formats,
    is_canceled_cb=None,
    log_cb=None,
):
    """
    Pobiera kafelek GeoTIFF z GUGiK WCS (z 5 próbami retry), weryfikując że serwer zwrócił
    numeryczny raster (Float32 / Int16+), a nie 8-bitowy obraz Byte (0..255).
    """
    xmin, ymin, xmax, ymax = bbox_2180
    last_error = None
    byte_fallback = None

    for fmt in candidate_formats:
        if is_canceled_cb and is_canceled_cb():
            raise RuntimeError("Pobieranie kafelka GUGiK zostało anulowane przez użytkownika.")

        params = urllib.parse.urlencode(
            {
                "SERVICE": "WCS",
                "VERSION": "1.0.0",
                "REQUEST": "GetCoverage",
                "COVERAGE": coverage_name,
                "CRS": "EPSG:2180",
                "RESPONSE_CRS": "EPSG:2180",
                "BBOX": f"{xmin},{ymin},{xmax},{ymax}",
                "RESX": str(resolution_m),
                "RESY": str(resolution_m),
                "FORMAT": fmt,
            }
        )
        url = f"{base_url}?{params}"
        try:
            data = http_get_bytes(
                url,
                timeout=90,
                max_retries=DEFAULT_MAX_RETRIES,
                action_label=f"GUGiK GetCoverage ({fmt})",
                is_canceled_cb=is_canceled_cb,
                log_cb=log_cb,
            )
        except Exception as err:
            if is_canceled_cb and is_canceled_cb():
                raise
            last_error = str(err)
            continue

        tiff_bytes = _extract_tiff_payload(data)
        payload = tiff_bytes if tiff_bytes is not None else data
        if payload[:20].lstrip().startswith(b"<"):
            last_error = payload[:400].decode("utf-8", errors="replace")
            continue

        ok, is_byte, dtype_name = _inspect_raster_bytes(payload)
        if not ok:
            last_error = f"Nieprawidłowy raster dla FORMAT={fmt} ({dtype_name})"
            continue

        if is_byte:
            if log_cb:
                log_cb(
                    f"GUGiK WCS: FORMAT={fmt} zwrócił 8-bitowy Byte (obcina wysokości > 255 m) – sprawdzam kolejny format..."
                )
            byte_fallback = (fmt, dtype_name)
            continue

        if tiff_bytes is not None:
            with open(out_tif_path, "wb") as f:
                f.write(tiff_bytes)
        else:
            vsi_tmp = f"/vsimem/sun_energy_conv_{os.getpid()}.asc"
            gdal.FileFromMemBuffer(vsi_tmp, payload)
            try:
                gdal.Translate(
                    out_tif_path,
                    vsi_tmp,
                    format="GTiff",
                    outputSRS="EPSG:2180",
                    creationOptions=["COMPRESS=DEFLATE", "TILED=YES"],
                )
            finally:
                gdal.Unlink(vsi_tmp)

        return out_tif_path, fmt, dtype_name

    # Awaryjna próba WCS 2.0.1
    try:
        px_w = max(2, int(round((xmax - xmin) / float(resolution_m))))
        px_h = max(2, int(round((ymax - ymin) / float(resolution_m))))
        q_pairs = [
            ("SERVICE", "WCS"),
            ("VERSION", "2.0.1"),
            ("REQUEST", "GetCoverage"),
            ("COVERAGEID", coverage_name),
            ("FORMAT", "image/tiff"),
            ("SUBSET", f"x({xmin},{xmax})"),
            ("SUBSET", f"y({ymin},{ymax})"),
            ("SCALESIZE", f"x({px_w}),y({px_h})"),
        ]
        url = f"{base_url}?{urllib.parse.urlencode(q_pairs)}"
        data = http_get_bytes(
            url,
            timeout=90,
            max_retries=DEFAULT_MAX_RETRIES,
            action_label="GUGiK WCS 2.0.1",
            is_canceled_cb=is_canceled_cb,
            log_cb=log_cb,
        )
        tiff_bytes = _extract_tiff_payload(data)
        if tiff_bytes is not None:
            ok, is_byte, dtype_name = _inspect_raster_bytes(tiff_bytes)
            if ok and not is_byte:
                with open(out_tif_path, "wb") as f:
                    f.write(tiff_bytes)
                return out_tif_path, "WCS2.0.1/image/tiff", dtype_name
    except Exception as wcs2_err:
        if is_canceled_cb and is_canceled_cb():
            raise
        last_error = f"{last_error} | WCS 2.0.1: {wcs2_err}"

    if byte_fallback is not None:
        raise RuntimeError(
            f"Serwer GUGiK WCS zwrócił wyłącznie 8-bitowy obraz Byte (0–255) zamiast danych "
            f"wysokościowych Float32 (przetestowane formaty: {', '.join(candidate_formats)}). "
            f"Sprawdź dostępność usługi GUGiK lub użyj globalnego modelu ALOS/Copernicus."
        )

    raise RuntimeError(
        f"Serwer GUGiK WCS nie zwrócił poprawnego pliku wysokościowego GeoTIFF po wszystkich próbach. "
        f"Ostatni błąd: {last_error}"
    )


def fetch_gugik_dsm(
    product,
    bbox_2180,
    resolution_m,
    out_tif_path,
    is_canceled_cb=None,
    progress_cb=None,
    log_cb=None,
):
    """
    Pobiera wycinek NMPT/NMT z GUGiK WCS w układzie EPSG:2180 jako numeryczny GeoTIFF (Float32).
    Automatycznie ponawia połączenia (5 prób), wykrywa formaty i kafelkuje duże obszary.
    """
    product_key = product.upper()
    if product_key not in GUGIK_WCS_URLS:
        raise ValueError(f"Nieznany produkt GUGiK: {product}")

    base_url = GUGIK_WCS_URLS[product_key]
    coverage_name = discover_wcs_coverage(
        base_url, is_canceled_cb=is_canceled_cb, log_cb=log_cb
    )
    candidate_formats = discover_wcs_formats(
        base_url, coverage_name, is_canceled_cb=is_canceled_cb, log_cb=log_cb
    )
    if log_cb:
        log_cb(
            f"GUGiK WCS ({product_key}): pokrycie={coverage_name}, "
            f"formaty={', '.join(candidate_formats[:4])}"
        )

    xmin, ymin, xmax, ymax = bbox_2180
    width_m = xmax - xmin
    height_m = ymax - ymin
    if width_m <= 0 or height_m <= 0:
        raise ValueError("Nieprawidłowy zasięg BBOX (szerokość lub wysokość <= 0).")

    px_w = width_m / float(resolution_m)
    px_h = height_m / float(resolution_m)

    nx = max(1, int(math.ceil(px_w / MAX_TILE_PIXELS)))
    ny = max(1, int(math.ceil(px_h / MAX_TILE_PIXELS)))

    if nx == 1 and ny == 1:
        if is_canceled_cb and is_canceled_cb():
            return None
        _path, chosen_fmt, dtype_name = _download_single_wcs_tile(
            base_url,
            coverage_name,
            bbox_2180,
            resolution_m,
            out_tif_path,
            candidate_formats,
            is_canceled_cb=is_canceled_cb,
            log_cb=log_cb,
        )
        if log_cb:
            log_cb(f"GUGiK WCS ({product_key}): pobrano poprawnie ({chosen_fmt}, typ={dtype_name}).")
        if progress_cb:
            progress_cb(100.0)
        return out_tif_path

    total_tiles = nx * ny
    if log_cb:
        log_cb(f"Duży obszar ({int(px_w)}x{int(px_h)} px) – pobieranie w {total_tiles} kafelkach...")

    tile_w = width_m / nx
    tile_h = height_m / ny
    tile_paths = []
    locked_formats = list(candidate_formats)

    with tempfile.TemporaryDirectory(prefix="sun_energy_wcs_") as tmpdir:
        idx = 0
        for iy in range(ny):
            for ix in range(nx):
                if is_canceled_cb and is_canceled_cb():
                    return None
                tx0 = xmin + ix * tile_w
                tx1 = min(xmax, tx0 + tile_w)
                ty0 = ymin + iy * tile_h
                ty1 = min(ymax, ty0 + tile_h)
                tile_file = os.path.join(tmpdir, f"tile_{iy}_{ix}.tif")
                _p, chosen_fmt, dtype_name = _download_single_wcs_tile(
                    base_url,
                    coverage_name,
                    (tx0, ty0, tx1, ty1),
                    resolution_m,
                    tile_file,
                    locked_formats,
                    is_canceled_cb=is_canceled_cb,
                    log_cb=log_cb,
                )
                if idx == 0 and chosen_fmt in locked_formats:
                    locked_formats = [chosen_fmt] + [f for f in locked_formats if f != chosen_fmt]
                    if log_cb:
                        log_cb(f"GUGiK WCS ({product_key}): wybrano format {chosen_fmt} (typ={dtype_name}).")
                tile_paths.append(tile_file)
                idx += 1
                if progress_cb:
                    progress_cb(100.0 * idx / total_tiles)

        vrt_path = os.path.join(tmpdir, "mosaic.vrt")
        vrt_ds = gdal.BuildVRT(vrt_path, tile_paths)
        if vrt_ds is None:
            raise RuntimeError("Nie udało się złożyć kafelków GUGiK w wirtualny raster VRT.")
        vrt_ds = None

        gdal.Translate(
            out_tif_path,
            vrt_path,
            format="GTiff",
            creationOptions=["COMPRESS=DEFLATE", "TILED=YES"],
        )

    return out_tif_path
