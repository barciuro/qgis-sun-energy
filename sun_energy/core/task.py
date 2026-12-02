# -*- coding: utf-8 -*-
import os
import traceback

import numpy as np
from qgis.core import QgsTask
from qgis.PyQt.QtCore import pyqtSignal

from .global_dem import fetch_global_dem
from .i18n import tr
from .gugik_wcs import fetch_gugik_dsm
from .open_meteo import fetch_open_meteo_best_match
from .solar_engine import (
    compute_horizon_and_svf,
    compute_solar_potential,
    save_raster_and_stats,
    save_single_band_tif,
)
from .terrain_utils import (
    bbox_center_to_wgs84,
    bbox_to_wgs84,
    compute_crop_window,
    create_constant_terrain_grid,
    load_dsm_and_compute_terrain,
    rasterize_features_to_id_mask,
    warp_and_clip_dsm,
)


def _ensure_dir_writable(out_dir, lang="pl"):
    """Sprawdza możliwość zapisu w folderze docelowym przed pobraniem danych."""
    os.makedirs(out_dir, exist_ok=True)
    probe = os.path.join(out_dir, ".sun_energy_write_test.tmp")
    try:
        with open(probe, "wb") as f:
            f.write(b"ok")
    except OSError as err:
        raise RuntimeError(tr("task_dir_not_writable", lang, out_dir=out_dir, err=err))
    finally:
        if os.path.exists(probe):
            try:
                os.remove(probe)
            except OSError:
                pass


def _resolve_unique_base_name(out_dir, base_name, p):
    """
    Chroni przed błędem Windows 'Permission denied' przy nadpisywaniu pliku otwartego w QGIS:
    jeśli którykolwiek docelowy plik już istnieje, automatycznie nadaje sufiks _2, _3, ...
    """
    agg = p["aggregation"]
    terrain_mode = p["terrain_mode"]

    def _candidate_paths(name):
        paths = [
            os.path.join(out_dir, f"{name}_{agg}.tif"),
            os.path.join(out_dir, f"{name}_{agg}_statystyki.csv"),
            os.path.join(out_dir, f"{name}_{agg}_obiekty.csv"),
            os.path.join(out_dir, f"{name}_svf.tif"),
        ]
        if terrain_mode == "gugik":
            paths.append(os.path.join(out_dir, f"{name}_gugik_{p['gugik_product'].lower()}.tif"))
        elif terrain_mode == "global_dem" and p.get("global_dem_model"):
            paths.append(os.path.join(out_dir, f"{name}_{p['global_dem_model'].lower()}.tif"))
        elif terrain_mode == "dsm":
            paths.append(os.path.join(out_dir, f"{name}_dsm_prepared.tif"))
        return paths

    if not any(os.path.exists(fp) for fp in _candidate_paths(base_name)):
        return base_name

    for n in range(2, 1000):
        cand = f"{base_name}_{n}"
        if not any(os.path.exists(fp) for fp in _candidate_paths(cand)):
            return cand

    import time
    return f"{base_name}_{int(time.time())}"


class SunEnergyTask(QgsTask):
    """Wielowątkowe zadanie QGIS wykonujące pobieranie danych i obliczenia w tle."""

    status_changed = pyqtSignal(str)
    finished_with_result = pyqtSignal(dict)
    failed_with_error = pyqtSignal(str)

    def __init__(self, params):
        can_cancel = QgsTask.Flag.CanCancel if hasattr(QgsTask, "Flag") else QgsTask.CanCancel
        self.lang = params.get("lang", "pl")
        super().__init__(tr("task_desc", self.lang), can_cancel)
        self.params = params
        self.result_data = None
        self.error_msg = None
        self.logs = []

    def _log(self, msg):
        self.logs.append(msg)
        self.status_changed.emit(msg)

    def run(self):
        try:
            p = self.params
            _ensure_dir_writable(p["output_dir"], self.lang)
            orig_base = p["base_name"]
            base_name = _resolve_unique_base_name(p["output_dir"], orig_base, p)
            if base_name != orig_base:
                self._log(tr("task_unique_name", self.lang, orig=orig_base, new=base_name))
            target_bbox = p["target_bbox"]
            target_crs_wkt = p["target_crs_wkt"]
            terrain_mode = p["terrain_mode"]  # "gugik", "global_dem", "dsm", "manual"
            use_shading = bool(p["enable_shading"]) and (terrain_mode != "manual")
            buf = float(p["shadow_max_dist_m"]) if use_shading else 0.0

            if terrain_mode == "global_dem":
                fetch_buf = max(buf, 4.0 * float(p["resolution_m"]))
            else:
                fetch_buf = buf

            fetch_bbox = (
                target_bbox[0] - fetch_buf,
                target_bbox[1] - fetch_buf,
                target_bbox[2] + fetch_buf,
                target_bbox[3] + fetch_buf,
            )

            dsm_out_path = None
            dsm_layer_label = None
            svf_out_path = None
            horizon_alt = None
            svf_inner = None

            self.setProgress(2.0)

            if terrain_mode == "gugik":
                product = p["gugik_product"]
                self._log(tr("task_fetch_gugik", self.lang, product=product))
                dsm_out_path = os.path.join(
                    p["output_dir"], f"{base_name}_gugik_{product.lower()}.tif"
                )
                dsm_layer_label = f"GUGiK {product}"
                res_path = fetch_gugik_dsm(
                    product=product,
                    bbox_2180=fetch_bbox,
                    resolution_m=p["resolution_m"],
                    out_tif_path=dsm_out_path,
                    is_canceled_cb=self.isCanceled,
                    progress_cb=lambda pct: self.setProgress(2.0 + 0.23 * pct),
                    log_cb=self._log,
                )
                if res_path is None or self.isCanceled():
                    return False

                z_clean, slope_full, aspect_full, valid_full, gt_full, proj, resx, resy = (
                    load_dsm_and_compute_terrain(dsm_out_path)
                )
                rows, cols = z_clean.shape
                r0, r1, c0, c1, gt_inner = compute_crop_window(gt_full, rows, cols, target_bbox)
                slope_inner = slope_full[r0:r1, c0:c1]
                aspect_inner = aspect_full[r0:r1, c0:c1]
                valid_inner = valid_full[r0:r1, c0:c1]

            elif terrain_mode == "global_dem":
                model_id = p["global_dem_model"]
                self._log(tr("task_fetch_global", self.lang, model=model_id))
                dsm_out_path = os.path.join(
                    p["output_dir"], f"{base_name}_{model_id.lower()}.tif"
                )
                dsm_layer_label = f"Global DEM – {model_id}"
                wgs84_fetch_bbox = bbox_to_wgs84(fetch_bbox, target_crs_wkt)
                res_path = fetch_global_dem(
                    model_id=model_id,
                    wgs84_bbox=wgs84_fetch_bbox,
                    target_crs_wkt=target_crs_wkt,
                    target_bbox=fetch_bbox,
                    resolution_m=p["resolution_m"],
                    out_tif_path=dsm_out_path,
                    api_key=p.get("opentopo_api_key", ""),
                    cache_dir=p.get("dem_cache_dir"),
                    is_canceled_cb=self.isCanceled,
                    progress_cb=lambda pct: self.setProgress(2.0 + 0.23 * pct),
                    log_cb=self._log,
                )
                if res_path is None or self.isCanceled():
                    return False

                z_clean, slope_full, aspect_full, valid_full, gt_full, proj, resx, resy = (
                    load_dsm_and_compute_terrain(dsm_out_path)
                )
                rows, cols = z_clean.shape
                r0, r1, c0, c1, gt_inner = compute_crop_window(gt_full, rows, cols, target_bbox)
                slope_inner = slope_full[r0:r1, c0:c1]
                aspect_inner = aspect_full[r0:r1, c0:c1]
                valid_inner = valid_full[r0:r1, c0:c1]

            elif terrain_mode == "dsm":
                self._log(tr("task_prep_dsm", self.lang))
                tmp_dsm = os.path.join(p["output_dir"], f"{base_name}_dsm_prepared.tif")
                warp_and_clip_dsm(
                    src_dsm_path=p["dsm_path"],
                    target_bbox=fetch_bbox if p["clip_dsm_to_bbox"] else None,
                    target_crs_wkt=target_crs_wkt,
                    out_tif_path=tmp_dsm,
                    resolution_m=p.get("dsm_target_res_m"),
                )
                dsm_out_path = tmp_dsm
                self.setProgress(20.0)

                z_clean, slope_full, aspect_full, valid_full, gt_full, proj, resx, resy = (
                    load_dsm_and_compute_terrain(dsm_out_path)
                )
                rows, cols = z_clean.shape
                if p["clip_dsm_to_bbox"]:
                    r0, r1, c0, c1, gt_inner = compute_crop_window(gt_full, rows, cols, target_bbox)
                else:
                    r0, r1, c0, c1, gt_inner = 0, rows, 0, cols, gt_full

                slope_inner = slope_full[r0:r1, c0:c1]
                aspect_inner = aspect_full[r0:r1, c0:c1]
                valid_inner = valid_full[r0:r1, c0:c1]

            else:
                self._log(tr("task_manual_grid", self.lang))
                slope_inner, aspect_inner, valid_inner, gt_inner, proj, resx, resy = (
                    create_constant_terrain_grid(
                        bbox=target_bbox,
                        resolution_m=p["resolution_m"],
                        crs_wkt=target_crs_wkt,
                        slope_deg=p["manual_slope_deg"],
                        aspect_deg=p["manual_aspect_deg"],
                    )
                )
                z_clean = None
                self.setProgress(20.0)

            if self.isCanceled():
                return False

            id_mask = None
            features_info = p.get("features_info") or []
            if features_info:
                self._log(tr("task_masking", self.lang, count=len(features_info)))
                id_mask = rasterize_features_to_id_mask(
                    features_info=features_info,
                    crs_wkt=proj,
                    gt=gt_inner,
                    rows=slope_inner.shape[0],
                    cols=slope_inner.shape[1],
                )
                valid_inner = valid_inner & (id_mask > 0)
                if not np.any(valid_inner):
                    raise RuntimeError(
                        tr("task_no_overlap", self.lang)
                    )

            if use_shading and z_clean is not None:
                self._log(tr("task_shading", self.lang))
                horizon_alt, svf_inner = compute_horizon_and_svf(
                    z_clean=z_clean,
                    valid_mask=valid_full,
                    slope_inner=slope_inner,
                    aspect_inner=aspect_inner,
                    resx=resx,
                    resy=resy,
                    crop_slice=(r0, r1, c0, c1),
                    num_azimuths=int(p["shadow_azimuths"]),
                    max_dist_m=float(p["shadow_max_dist_m"]),
                    is_canceled_cb=self.isCanceled,
                    progress_cb=lambda pct: self.setProgress(25.0 + 0.25 * pct),
                    log_cb=self._log,
                )
                if horizon_alt is None or self.isCanceled():
                    return False

                if p.get("save_svf_raster", False):
                    svf_out_path = os.path.join(p["output_dir"], f"{base_name}_svf.tif")
                    save_single_band_tif(svf_inner, valid_inner, gt_inner, proj, svf_out_path, "SVF")
            else:
                self.setProgress(50.0)

            self._log(tr("task_open_meteo", self.lang))
            lat, lon = bbox_center_to_wgs84(target_bbox, target_crs_wkt)
            times, ghi, dni, dhi, from_cache = fetch_open_meteo_best_match(
                lat=lat,
                lon=lon,
                start_date=p["start_date"],
                end_date=p["end_date"],
                cache_db_path=p.get("cache_db_path"),
                use_cache=bool(p.get("use_cache", True)),
                is_canceled_cb=self.isCanceled,
                log_cb=self._log,
            )
            self.setProgress(60.0)

            if self.isCanceled():
                return False

            self._log(tr("task_compute", self.lang))
            accumulators = compute_solar_potential(
                slope_rad=slope_inner,
                aspect_rad=aspect_inner,
                valid_mask=valid_inner,
                times=times,
                ghi=ghi,
                dni=dni,
                dhi=dhi,
                lat=lat,
                lon=lon,
                aggregation=p["aggregation"],
                albedo=float(p["albedo"]),
                horizon_alt=horizon_alt,
                svf=svf_inner,
                is_canceled_cb=self.isCanceled,
                progress_cb=lambda pct: self.setProgress(60.0 + 0.32 * pct),
                log_cb=self._log,
            )
            if accumulators is None or self.isCanceled():
                return False

            self._log(tr("task_saving", self.lang))
            out_tif = os.path.join(p["output_dir"], f"{base_name}_{p['aggregation']}.tif")
            out_csv = (
                os.path.join(p["output_dir"], f"{base_name}_{p['aggregation']}_statystyki.csv")
                if p.get("generate_table", True)
                else None
            )
            out_zonal_csv = (
                os.path.join(p["output_dir"], f"{base_name}_{p['aggregation']}_obiekty.csv")
                if (p.get("generate_table", True) and len(features_info) > 0)
                else None
            )

            manual_area = (
                float(p["manual_area_m2"])
                if (terrain_mode == "manual" and p.get("use_manual_area", False))
                else None
            )

            stats_rows, zonal_rows, vmin, vmax = save_raster_and_stats(
                accumulators=accumulators,
                slope_rad=slope_inner,
                valid_mask=valid_inner,
                gt=gt_inner,
                proj=proj,
                resx=resx,
                resy=resy,
                out_tif=out_tif,
                out_csv=out_csv,
                out_zonal_csv=out_zonal_csv,
                id_mask=id_mask,
                features_info=features_info,
                manual_area_override_m2=manual_area,
            )

            self.setProgress(100.0)
            load_dem = terrain_mode in ("gugik", "global_dem") and p.get("load_downloaded_dem", False)
            self.result_data = {
                "out_tif": out_tif,
                "out_csv": out_csv,
                "out_zonal_csv": out_zonal_csv if zonal_rows else None,
                "svf_tif": svf_out_path,
                "dsm_tif": dsm_out_path if load_dem else None,
                "dsm_label": dsm_layer_label or tr("lyr_dem_default", self.lang),
                "vmin": vmin,
                "vmax": vmax,
                "stats_rows": stats_rows,
                "zonal_count": len(zonal_rows),
                "from_cache": from_cache,
                "use_shading": use_shading,
                "aggregation": p["aggregation"],
                "logs": self.logs,
            }
            return True

        except Exception as err:
            self.error_msg = f"{err}\n\n{traceback.format_exc()}"
            return False

    def finished(self, result):
        if result and self.result_data is not None:
            self.finished_with_result.emit(self.result_data)
        elif self.isCanceled():
            self.failed_with_error.emit(tr("task_canceled", self.lang))
        else:
            self.failed_with_error.emit(self.error_msg or tr("task_unknown_err", self.lang))
