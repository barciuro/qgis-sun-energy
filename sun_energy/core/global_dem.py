# -*- coding: utf-8 -*-
import gzip
import math
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
from qgis.PyQt.QtXml import QDomDocument

from .http_utils import (
    DEFAULT_MAX_RETRIES,
    USER_AGENT,
    http_download_file,
    http_get_bytes,
    http_head_exists,
)

try:
    from osgeo import gdal
    gdal.UseExceptions()
except ImportError:
    gdal = None

OPENTOPO_S3_BASE = "https://opentopography.s3.sdsc.edu/raster"
OPENTOPO_API_URL = "https://portal.opentopography.org/API/globaldem"
COP30_S3_BASE = "https://copernicus-dem-30m.s3.amazonaws.com"
AWS_SKADI_BASE = "https://s3.amazonaws.com/elevation-tiles-prod/skadi"

GLOBAL_DEM_INFO = {
    "AW3D30": {
        "name": "ALOS World 3D 30m (AW3D30 – DSM)",
        "native_res_m": 30.0,
        "min_lat": -82.0,
        "max_lat": 82.0,
    },
    "SRTMGL1": {
        "name": "SRTM GL1 30m (60°S–60°N)",
        "native_res_m": 30.0,
        "min_lat": -56.0,
        "max_lat": 60.0,
    },
    "COP30": {
        "name": "Copernicus DEM GLO-30 (30m – DSM)",
        "native_res_m": 30.0,
        "min_lat": -90.0,
        "max_lat": 90.0,
    },
}


def compute_1deg_tiles(west, south, east, north):
    """Zwraca posortowaną listę krotek (lat_int, lon_int) południowo-zachodnich narożników kafelków 1°x1°."""
    lat_min = int(math.floor(south))
    lat_max = int(math.floor(north - 1e-9)) if north > south else lat_min
    lon_min = int(math.floor(west))
    lon_max = int(math.floor(east - 1e-9)) if east > west else lon_min

    tiles = []
    for lat in range(lat_min, lat_max + 1):
        for lon in range(lon_min, lon_max + 1):
            tiles.append((lat, lon))
    return tiles


def format_tile_coords(lat_int, lon_int, lat_digits=2):
    ns = "N" if lat_int >= 0 else "S"
    ew = "E" if lon_int >= 0 else "W"
    return f"{ns}{abs(lat_int):0{lat_digits}d}", f"{ew}{abs(lon_int):03d}"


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


def parse_s3_list_xml(xml_bytes):
    """Parsuje odpowiedź S3 ListObjectsV2 XML -> (lista_kluczy, lista_podkatalogów)."""
    doc = _parse_dom(xml_bytes)
    if doc is None:
        return [], []
    keys = []
    prefixes = []
    for elem in _iter_elements(doc.documentElement()):
        tag = _local_tag(elem)
        if tag == "Contents":
            child = elem.firstChildElement()
            while not child.isNull():
                if _local_tag(child) == "Key":
                    txt = child.text().strip()
                    if txt:
                        keys.append(txt)
                child = child.nextSiblingElement()
        elif tag == "CommonPrefixes":
            child = elem.firstChildElement()
            while not child.isNull():
                if _local_tag(child) == "Prefix":
                    txt = child.text().strip()
                    if txt:
                        prefixes.append(txt)
                child = child.nextSiblingElement()
    return keys, prefixes


def _s3_list_objects(
    bucket_url, prefix, delimiter=None, max_keys=100, is_canceled_cb=None, log_cb=None
):
    query = {
        "list-type": "2",
        "prefix": prefix,
        "max-keys": str(max_keys),
    }
    if delimiter:
        query["delimiter"] = delimiter
    url = f"{bucket_url}?{urllib.parse.urlencode(query)}"
    xml_bytes = http_get_bytes(
        url,
        timeout=30,
        max_retries=DEFAULT_MAX_RETRIES,
        action_label="Global DEM S3 List",
        is_canceled_cb=is_canceled_cb,
        log_cb=log_cb,
    )
    return parse_s3_list_xml(xml_bytes)


def _configure_gdal_vsicurl():
    if gdal is None:
        return
    gdal.SetConfigOption("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    gdal.SetConfigOption("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif,.tiff,.vrt,.hgt")
    gdal.SetConfigOption("GDAL_HTTP_TIMEOUT", "45")
    gdal.SetConfigOption("GDAL_HTTP_USERAGENT", USER_AGENT)
    gdal.SetConfigOption("GDAL_HTTP_MAX_RETRY", str(DEFAULT_MAX_RETRIES))
    gdal.SetConfigOption("GDAL_HTTP_RETRY_DELAY", "3")


def _url_exists(url, is_canceled_cb=None, log_cb=None):
    return http_head_exists(
        url,
        timeout=20,
        max_retries=DEFAULT_MAX_RETRIES,
        action_label="Global DEM HEAD",
        is_canceled_cb=is_canceled_cb,
        log_cb=log_cb,
    )


def _download_file(url, dest_path, timeout=90, action_label="Global DEM", is_canceled_cb=None, log_cb=None):
    return http_download_file(
        url,
        dest_path,
        timeout=timeout,
        max_retries=DEFAULT_MAX_RETRIES,
        action_label=action_label,
        is_canceled_cb=is_canceled_cb,
        log_cb=log_cb,
    )


def _warp_sources_to_target(src_list, target_crs_wkt, target_bbox, resolution_m, out_tif_path):
    """Składa listę źródeł (lokalne pliki lub /vsicurl/) i przycina/reprojektuje do target_bbox."""
    if not src_list:
        raise RuntimeError("Brak dostępnych kafelków wysokościowych dla wskazanego obszaru.")

    _configure_gdal_vsicurl()

    warp_opts = gdal.WarpOptions(
        format="GTiff",
        dstSRS=target_crs_wkt,
        outputBounds=list(target_bbox),
        xRes=float(resolution_m),
        yRes=float(resolution_m),
        resampleAlg=gdal.GRA_Bilinear,
        dstNodata=-9999.0,
        creationOptions=["COMPRESS=DEFLATE", "TILED=YES"],
    )

    if len(src_list) == 1:
        ds = gdal.Warp(out_tif_path, src_list[0], options=warp_opts)
    else:
        with tempfile.TemporaryDirectory(prefix="sun_energy_dem_vrt_") as tmpdir:
            vrt_path = os.path.join(tmpdir, "mosaic.vrt")
            vrt_ds = gdal.BuildVRT(vrt_path, src_list)
            if vrt_ds is None:
                raise RuntimeError("Nie udało się utworzyć mozaiki VRT dla pobranych kafelków DEM.")
            vrt_ds = None
            ds = gdal.Warp(out_tif_path, vrt_path, options=warp_opts)

    if ds is None:
        raise RuntimeError("GDAL Warp nie utworzył docelowego rastra DEM.")
    ds = None
    return out_tif_path


def _fetch_via_opentopo_rest_api(
    model_id,
    wgs84_bbox,
    target_crs_wkt,
    target_bbox,
    resolution_m,
    out_tif_path,
    api_key,
    is_canceled_cb=None,
    log_cb=None,
):
    west, south, east, north = wgs84_bbox
    if log_cb:
        log_cb(f"OpenTopography REST API: pobieranie {model_id}...")

    params = urllib.parse.urlencode(
        {
            "demtype": model_id,
            "south": f"{south:.6f}",
            "north": f"{north:.6f}",
            "west": f"{west:.6f}",
            "east": f"{east:.6f}",
            "outputFormat": "GTiff",
            "API_Key": api_key.strip(),
        }
    )
    url = f"{OPENTOPO_API_URL}?{params}"

    with tempfile.TemporaryDirectory(prefix="sun_energy_otapi_") as tmpdir:
        raw_tif = os.path.join(tmpdir, f"{model_id.lower()}_raw.tif")
        try:
            data = http_get_bytes(
                url,
                timeout=120,
                max_retries=DEFAULT_MAX_RETRIES,
                action_label=f"OpenTopography API ({model_id})",
                is_canceled_cb=is_canceled_cb,
                log_cb=log_cb,
            )
        except urllib.error.HTTPError as err:
            body = ""
            try:
                body = err.read().decode("utf-8", errors="replace")
            except (OSError, ValueError):
                body = ""
            raise RuntimeError(f"Błąd OpenTopography API (HTTP {err.code}): {body[:300]}")

        if data[:2] not in (b"II", b"MM"):
            txt = data[:400].decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenTopography API nie zwróciło pliku GeoTIFF: {txt}")

        with open(raw_tif, "wb") as f:
            f.write(data)

        return _warp_sources_to_target(
            [raw_tif], target_crs_wkt, target_bbox, resolution_m, out_tif_path
        )


def _discover_aw3d30_sources(tiles, is_canceled_cb=None, log_cb=None):
    """
    Odkrywa publiczne źródła AW3D30 na OpenTopography S3 (bez klucza API).
    Zwraca (vrt_url_lub_None, lista_url_kafelków).
    """
    keys, prefixes = _s3_list_objects(
        OPENTOPO_S3_BASE,
        "AW3D30/",
        delimiter="/",
        max_keys=100,
        is_canceled_cb=is_canceled_cb,
        log_cb=log_cb,
    )

    vrt_url = None
    for k in keys:
        kl = k.lower()
        if kl.endswith(".vrt") and "ellip" not in kl:
            vrt_url = f"{OPENTOPO_S3_BASE}/{k}"
            break

    sub_prefix = None
    for p in prefixes:
        if "ellip" not in p.lower():
            sub_prefix = p
            break
    if sub_prefix is None and prefixes:
        sub_prefix = prefixes[0]
    if sub_prefix is None:
        sub_prefix = "AW3D30/AW3D30_global/"

    tile_urls = []
    for lat_i, lon_i in tiles:
        if is_canceled_cb and is_canceled_cb():
            return vrt_url, tile_urls
        ns3, ew3 = format_tile_coords(lat_i, lon_i, lat_digits=3)
        ns2, _ = format_tile_coords(lat_i, lon_i, lat_digits=2)
        candidates = [
            f"{sub_prefix}ALPSMLC30_{ns3}{ew3}_DSM",
            f"{sub_prefix}{ns3}{ew3}_AVE_DSM",
            f"{sub_prefix}{ns2}{ew3}",
        ]
        found_key = None
        for cand_prefix in candidates:
            try:
                t_keys, _ = _s3_list_objects(
                    OPENTOPO_S3_BASE,
                    cand_prefix,
                    max_keys=10,
                    is_canceled_cb=is_canceled_cb,
                    log_cb=log_cb,
                )
            except Exception:
                if is_canceled_cb and is_canceled_cb():
                    raise
                t_keys = []
            for tk in t_keys:
                if tk.lower().endswith(".tif"):
                    found_key = tk
                    break
            if found_key:
                break

        if found_key:
            tile_urls.append(f"{OPENTOPO_S3_BASE}/{found_key}")

    if log_cb:
        if vrt_url:
            log_cb(f"ALOS AW3D30: znaleziono globalny VRT + {len(tile_urls)} kafelków na S3.")
        else:
            log_cb(f"ALOS AW3D30: znaleziono {len(tile_urls)} z {len(tiles)} kafelków na S3.")

    return vrt_url, tile_urls


def _build_srtm_tile_urls(tiles):
    """Zwraca listy URL-i (OpenTopography COG TIF, AWS Skadi HGT.GZ) dla kafelków 1°x1°."""
    ot_urls = []
    skadi_urls = []
    for lat_i, lon_i in tiles:
        ns2, ew3 = format_tile_coords(lat_i, lon_i, lat_digits=2)
        code = f"{ns2}{ew3}"
        ot_urls.append(f"{OPENTOPO_S3_BASE}/SRTM_GL1/SRTM_GL1_srtm/{code}.tif")
        skadi_urls.append(f"{AWS_SKADI_BASE}/{ns2}/{code}.hgt.gz")
    return ot_urls, skadi_urls


def _build_cop30_tile_urls(tiles):
    """Zwraca listę publicznych URL-i COG dla Copernicus DEM GLO-30 na AWS S3."""
    urls = []
    for lat_i, lon_i in tiles:
        ns2, ew3 = format_tile_coords(lat_i, lon_i, lat_digits=2)
        tile_name = f"Copernicus_DSM_COG_10_{ns2}_00_{ew3}_00_DEM"
        urls.append(f"{COP30_S3_BASE}/{tile_name}/{tile_name}.tif")
    return urls


def _try_warp_vsicurl_tiles(
    tile_urls,
    target_crs_wkt,
    target_bbox,
    resolution_m,
    out_tif_path,
    check_exists=True,
    is_canceled_cb=None,
    log_cb=None,
):
    existing = [
        u
        for u in tile_urls
        if (not check_exists or _url_exists(u, is_canceled_cb=is_canceled_cb, log_cb=log_cb))
    ]
    if not existing:
        raise RuntimeError(
            "Brak kafelków na serwerze dla wskazanego obszaru (obszar wodny lub poza zasięgiem)."
        )
    vsi_list = [f"/vsicurl/{u}" for u in existing]
    return _warp_sources_to_target(vsi_list, target_crs_wkt, target_bbox, resolution_m, out_tif_path)


def _download_and_warp_tiles(
    tile_urls,
    model_id,
    target_crs_wkt,
    target_bbox,
    resolution_m,
    out_tif_path,
    cache_dir=None,
    is_canceled_cb=None,
    progress_cb=None,
    log_cb=None,
):
    """Fallback: pobiera kafelki przez urllib z retry (5 prób) i lokalnym cache, a następnie składa w GDAL."""
    local_files = []
    use_tmp = cache_dir is None
    work_dir = (
        tempfile.mkdtemp(prefix=f"sun_energy_{model_id.lower()}_")
        if use_tmp
        else os.path.join(cache_dir, model_id.lower())
    )
    os.makedirs(work_dir, exist_ok=True)

    try:
        total = max(1, len(tile_urls))
        for idx, url in enumerate(tile_urls):
            if is_canceled_cb and is_canceled_cb():
                return None

            fname = os.path.basename(urllib.parse.urlparse(url).path)
            is_gz = fname.lower().endswith(".gz")
            final_name = fname[:-3] if is_gz else fname
            local_final = os.path.join(work_dir, final_name)

            if not os.path.exists(local_final):
                try:
                    if log_cb:
                        log_cb(f"{model_id}: pobieranie kafelka {idx + 1}/{total} ({fname})...")
                    if is_gz:
                        gz_path = os.path.join(work_dir, fname)
                        _download_file(
                            url,
                            gz_path,
                            action_label=f"{model_id} ({fname})",
                            is_canceled_cb=is_canceled_cb,
                            log_cb=log_cb,
                        )
                        with gzip.open(gz_path, "rb") as f_in, open(local_final, "wb") as f_out:
                            shutil.copyfileobj(f_in, f_out, length=65536)
                        try:
                            os.remove(gz_path)
                        except OSError:
                            pass
                    else:
                        _download_file(
                            url,
                            local_final,
                            action_label=f"{model_id} ({fname})",
                            is_canceled_cb=is_canceled_cb,
                            log_cb=log_cb,
                        )
                except urllib.error.HTTPError as err:
                    if err.code == 404:
                        if log_cb:
                            log_cb(f"{model_id}: brak kafelka {fname} (obszar wodny) – pomijam.")
                        continue
                    raise

            if os.path.exists(local_final):
                local_files.append(local_final)

            if progress_cb:
                progress_cb(10.0 + 75.0 * (idx + 1) / total)

        if not local_files:
            raise RuntimeError(
                f"Nie znaleziono żadnych kafelków {model_id} dla wskazanego obszaru."
            )

        res = _warp_sources_to_target(
            local_files, target_crs_wkt, target_bbox, resolution_m, out_tif_path
        )
        if progress_cb:
            progress_cb(100.0)
        return res
    finally:
        if use_tmp:
            shutil.rmtree(work_dir, ignore_errors=True)


def fetch_global_dem(
    model_id,
    wgs84_bbox,
    target_crs_wkt,
    target_bbox,
    resolution_m,
    out_tif_path,
    api_key="",
    cache_dir=None,
    is_canceled_cb=None,
    progress_cb=None,
    log_cb=None,
):
    """
    Pobiera globalny model wysokościowy (AW3D30 / SRTMGL1 / COP30), przycina i reprojektuje
    do metrycznego target_crs_wkt oraz target_bbox.
    Wszystkie połączenia HTTP korzystają z 5 prób ponowienia (retry) z logowaniem statusu.
    """
    model_key = model_id.upper()
    if model_key not in GLOBAL_DEM_INFO:
        raise ValueError(f"Nieznany globalny model wysokościowy: {model_id}")

    info = GLOBAL_DEM_INFO[model_key]
    west, south, east, north = wgs84_bbox

    if north < info["min_lat"] or south > info["max_lat"]:
        raise RuntimeError(
            f"Wybrany obszar ({south:.2f}°..{north:.2f}°) leży poza zasięgiem modelu {info['name']} "
            f"({info['min_lat']:.0f}°..{info['max_lat']:.0f}°). Wybierz ALOS AW3D30 lub Copernicus GLO-30."
        )

    if is_canceled_cb and is_canceled_cb():
        return None

    if api_key and api_key.strip():
        try:
            res = _fetch_via_opentopo_rest_api(
                model_key,
                wgs84_bbox,
                target_crs_wkt,
                target_bbox,
                resolution_m,
                out_tif_path,
                api_key,
                is_canceled_cb=is_canceled_cb,
                log_cb=log_cb,
            )
            if progress_cb:
                progress_cb(100.0)
            return res
        except Exception as api_err:
            if is_canceled_cb and is_canceled_cb():
                raise
            if log_cb:
                log_cb(f"OpenTopography API nie powiodło się ({api_err}) – przełączam na publiczne S3...")

    tiles = compute_1deg_tiles(west, south, east, north)
    if len(tiles) > 16:
        raise RuntimeError(
            f"Obszar obejmuje aż {len(tiles)} kafelków 1°×1°. Zmniejsz zasięg analizy."
        )

    if progress_cb:
        progress_cb(10.0)

    if model_key == "AW3D30":
        if log_cb:
            log_cb(f"ALOS AW3D30: wyszukiwanie danych dla {len(tiles)} kafelków 1°×1°...")
        vrt_url, tile_urls = _discover_aw3d30_sources(
            tiles, is_canceled_cb=is_canceled_cb, log_cb=log_cb
        )

        if tile_urls:
            try:
                if log_cb:
                    log_cb("ALOS AW3D30: szybki odczyt fragmentu COG (/vsicurl/)...")
                res = _try_warp_vsicurl_tiles(
                    tile_urls,
                    target_crs_wkt,
                    target_bbox,
                    resolution_m,
                    out_tif_path,
                    check_exists=False,
                    is_canceled_cb=is_canceled_cb,
                    log_cb=log_cb,
                )
                if progress_cb:
                    progress_cb(100.0)
                return res
            except Exception as vsi_err:
                if is_canceled_cb and is_canceled_cb():
                    raise
                if log_cb:
                    log_cb(f"ALOS /vsicurl/ niedostępny ({vsi_err}) – pobieranie kafelków lokalnie...")
                return _download_and_warp_tiles(
                    tile_urls,
                    model_key,
                    target_crs_wkt,
                    target_bbox,
                    resolution_m,
                    out_tif_path,
                    cache_dir=cache_dir,
                    is_canceled_cb=is_canceled_cb,
                    progress_cb=progress_cb,
                    log_cb=log_cb,
                )

        if vrt_url:
            if log_cb:
                log_cb("ALOS AW3D30: odczyt przez globalny VRT (/vsicurl/)...")
            res = _warp_sources_to_target(
                [f"/vsicurl/{vrt_url}"], target_crs_wkt, target_bbox, resolution_m, out_tif_path
            )
            if progress_cb:
                progress_cb(100.0)
            return res

        raise RuntimeError(
            "Nie udało się odnaleźć kafelków ALOS AW3D30 na publicznym serwerze S3 dla tego obszaru. "
            "Możesz podać bezpłatny klucz OpenTopography API albo wybrać Copernicus GLO-30 / SRTM."
        )

    if model_key == "SRTMGL1":
        ot_urls, skadi_urls = _build_srtm_tile_urls(tiles)
        if log_cb:
            log_cb(f"SRTM GL1 30m: pobieranie danych dla {len(tiles)} kafelków 1°×1°...")

        try:
            res = _try_warp_vsicurl_tiles(
                ot_urls,
                target_crs_wkt,
                target_bbox,
                resolution_m,
                out_tif_path,
                check_exists=True,
                is_canceled_cb=is_canceled_cb,
                log_cb=log_cb,
            )
            if progress_cb:
                progress_cb(100.0)
            return res
        except Exception as err_a:
            if is_canceled_cb and is_canceled_cb():
                raise
            if log_cb:
                log_cb(f"SRTM /vsicurl/ nie powiodło się ({err_a}) – próba pobrania kafelków...")

        try:
            return _download_and_warp_tiles(
                ot_urls,
                model_key,
                target_crs_wkt,
                target_bbox,
                resolution_m,
                out_tif_path,
                cache_dir=cache_dir,
                is_canceled_cb=is_canceled_cb,
                progress_cb=progress_cb,
                log_cb=log_cb,
            )
        except Exception as err_b:
            if is_canceled_cb and is_canceled_cb():
                raise
            if log_cb:
                log_cb(f"SRTM OpenTopography niedostępny ({err_b}) – przełączam na AWS Skadi (.hgt.gz)...")

        return _download_and_warp_tiles(
            skadi_urls,
            "SRTM_SKADI",
            target_crs_wkt,
            target_bbox,
            resolution_m,
            out_tif_path,
            cache_dir=cache_dir,
            is_canceled_cb=is_canceled_cb,
            progress_cb=progress_cb,
            log_cb=log_cb,
        )

    if model_key == "COP30":
        cop_urls = _build_cop30_tile_urls(tiles)
        if log_cb:
            log_cb(f"Copernicus DEM GLO-30: pobieranie danych dla {len(tiles)} kafelków 1°×1°...")

        try:
            res = _try_warp_vsicurl_tiles(
                cop_urls,
                target_crs_wkt,
                target_bbox,
                resolution_m,
                out_tif_path,
                check_exists=True,
                is_canceled_cb=is_canceled_cb,
                log_cb=log_cb,
            )
            if progress_cb:
                progress_cb(100.0)
            return res
        except Exception as err_a:
            if is_canceled_cb and is_canceled_cb():
                raise
            if log_cb:
                log_cb(f"Copernicus /vsicurl/ nie powiodło się ({err_a}) – pobieranie kafelków lokalnie...")

        return _download_and_warp_tiles(
            cop_urls,
            model_key,
            target_crs_wkt,
            target_bbox,
            resolution_m,
            out_tif_path,
            cache_dir=cache_dir,
            is_canceled_cb=is_canceled_cb,
            progress_cb=progress_cb,
            log_cb=log_cb,
        )

    raise RuntimeError(f"Nieobsługiwany model: {model_key}")
