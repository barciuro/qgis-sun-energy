# -*- coding: utf-8 -*-
import csv
import datetime as dt
import math
import time

import numpy as np

try:
    from osgeo import gdal
    gdal.UseExceptions()
except ImportError:
    gdal = None


def _build_progressive_distances(max_dist_m, step_m):
    """
    Gęste próbkowanie w pobliżu obiektu (co 1 piksel dla pierwszych 25 pikseli),
    co 2 piksele do 60 pikseli i co 3 piksele dalej — skaluje się zarówno dla 1 m (NMPT), jak i 30 m (ALOS/SRTM).
    """
    dists = []
    d = step_m
    near_lim = 25.0 * step_m
    mid_lim = 60.0 * step_m
    while d <= max_dist_m + 1e-6:
        dists.append(d)
        if d < near_lim:
            d += step_m
        elif d < mid_lim:
            d += 2.0 * step_m
        else:
            d += 3.0 * step_m
    return dists


def compute_horizon_and_svf(
    z_clean,
    valid_mask,
    slope_inner,
    aspect_inner,
    resx,
    resy,
    crop_slice,
    num_azimuths=36,
    max_dist_m=80.0,
    is_canceled_cb=None,
    progress_cb=None,
    log_cb=None,
):
    """
    Wyznacza:
    - horizon_alt: tablica (num_azimuths, h_inner, w_inner) kątów horyzontu [rad]
    - svf_inner: współczynnik widoczności nieba [0..1] (model Dozier & Frew dla stoku)
    """
    t0 = time.perf_counter()
    r0, r1, c0, c1 = crop_slice
    rows, cols = z_clean.shape
    h_in, w_in = r1 - r0, c1 - c0

    z_obs = np.where(valid_mask, z_clean, -1.0e9).astype(np.float32)
    horizon_alt = np.zeros((num_azimuths, h_in, w_in), dtype=np.float32)
    svf_accum = np.zeros((h_in, w_in), dtype=np.float32)

    cos_beta = np.cos(slope_inner)
    sin_beta = np.sin(slope_inner)

    step_m = min(resx, resy)
    base_dists = _build_progressive_distances(max_dist_m, step_m)
    az_step = 2.0 * math.pi / num_azimuths
    z_target = z_clean[r0:r1, c0:c1]

    for k in range(num_azimuths):
        if is_canceled_cb and is_canceled_cb():
            return None, None

        az = k * az_step
        sin_az = math.sin(az)
        cos_az = math.cos(az)

        offsets = []
        seen = set()
        for d in base_dists:
            dc = int(round(d * sin_az / resx))
            dr = int(round(-d * cos_az / resy))
            if (dr == 0 and dc == 0) or (dr, dc) in seen:
                continue
            seen.add((dr, dc))
            dist_m = math.hypot(dc * resx, dr * resy)
            offsets.append((dr, dc, dist_m))

        max_tan = np.zeros((h_in, w_in), dtype=np.float32)

        for dr, dc, dist_m in offsets:
            src_r0 = r0 + dr
            src_r1 = r1 + dr
            src_c0 = c0 + dc
            src_c1 = c1 + dc

            pad_top = max(0, -src_r0)
            pad_bot = max(0, src_r1 - rows)
            pad_left = max(0, -src_c0)
            pad_right = max(0, src_c1 - cols)

            if pad_top + pad_bot >= h_in or pad_left + pad_right >= w_in:
                continue

            tr0, tr1 = pad_top, h_in - pad_bot
            tc0, tc1 = pad_left, w_in - pad_right
            sr0, sr1 = src_r0 + pad_top, src_r1 - pad_bot
            sc0, sc1 = src_c0 + pad_left, src_c1 - pad_right

            tan_h = (z_obs[sr0:sr1, sc0:sc1] - z_target[tr0:tr1, tc0:tc1]) / dist_m
            np.maximum(max_tan[tr0:tr1, tc0:tc1], tan_h, out=max_tan[tr0:tr1, tc0:tc1])

        h_terr = np.arctan(max_tan)
        horizon_alt[k] = h_terr

        cos_dphi = np.cos(az - aspect_inner)
        h_self = np.arctan2(np.maximum(0.0, -sin_beta * cos_dphi), cos_beta)
        h_eff = np.maximum(h_terr, h_self)
        H = 0.5 * np.pi - h_eff

        sin_H = np.sin(H)
        cos_H = np.cos(H)
        svf_sector = cos_beta * (sin_H * sin_H) + sin_beta * cos_dphi * (H - sin_H * cos_H)
        svf_accum += np.maximum(0.0, svf_sector)

        if progress_cb:
            progress_cb(100.0 * (k + 1) / num_azimuths)

    svf_inner = np.clip(svf_accum / float(num_azimuths), 0.0, 1.0).astype(np.float32)
    elapsed = time.perf_counter() - t0
    if log_cb:
        log_cb(
            f"Zacienienie ({num_azimuths} kierunków, zasięg {max_dist_m:.0f} m) + SVF "
            f"policzone w {elapsed:.2f} s. Średni SVF = {float(np.mean(svf_inner)):.3f}."
        )
    return horizon_alt, svf_inner


def solar_position_utc(timestamp_utc, lat_deg, lon_deg):
    """
    Zwraca (zenith_rad, azimuth_rad, day_of_year) dla znacznika UTC.
    Azymut mierzony zgodnie z ruchem wskazówek zegara od północy (0=N, pi/2=E, pi=S).
    """
    doy = timestamp_utc.timetuple().tm_yday
    h_utc = timestamp_utc.hour + timestamp_utc.minute / 60.0 + timestamp_utc.second / 3600.0

    gamma = 2.0 * math.pi / 365.0 * (doy - 1.0 + (h_utc - 12.0) / 24.0)

    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2.0 * gamma)
        + 0.000907 * math.sin(2.0 * gamma)
        - 0.002697 * math.cos(3.0 * gamma)
        + 0.001480 * math.sin(3.0 * gamma)
    )

    tst = (h_utc * 60.0 + eqtime + 4.0 * lon_deg) % 1440.0
    ha_rad = math.radians(tst / 4.0 - 180.0)
    lat_rad = math.radians(lat_deg)

    cos_z = (
        math.sin(lat_rad) * math.sin(decl)
        + math.cos(lat_rad) * math.cos(decl) * math.cos(ha_rad)
    )
    cos_z = max(-1.0, min(1.0, cos_z))
    zenith_rad = math.acos(cos_z)

    u_east = -math.cos(decl) * math.sin(ha_rad)
    u_north = math.cos(lat_rad) * math.sin(decl) - math.sin(lat_rad) * math.cos(decl) * math.cos(ha_rad)
    azimuth_rad = math.atan2(u_east, u_north) % (2.0 * math.pi)

    return zenith_rad, azimuth_rad, doy


def period_key(ts, aggregation):
    if aggregation == "total":
        return "total"
    if aggregation == "year":
        return ts.strftime("%Y")
    if aggregation == "month":
        return ts.strftime("%Y-%m")
    if aggregation == "week":
        iso = ts.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    if aggregation == "day":
        return ts.strftime("%Y-%m-%d")
    if aggregation == "hour":
        return ts.strftime("%Y-%m-%dT%H:00")
    raise ValueError(f"Nieznana agregacja: {aggregation}")


def compute_solar_potential(
    slope_rad,
    aspect_rad,
    valid_mask,
    times,
    ghi,
    dni,
    dhi,
    lat,
    lon,
    aggregation="total",
    albedo=0.2,
    horizon_alt=None,
    svf=None,
    is_canceled_cb=None,
    progress_cb=None,
    log_cb=None,
):
    """Strumieniowe obliczenie potencjału POA [kWh/m2] modelem Hay-Davies."""
    t0 = time.perf_counter()
    cos_beta = np.cos(slope_rad)
    sin_beta = np.sin(slope_rad)
    iso_sky = 0.5 * (1.0 + cos_beta)
    ground_view = 0.5 * (1.0 - cos_beta)

    effective_sky_view = svf if svf is not None else iso_sky
    use_horizon = horizon_alt is not None
    if use_horizon:
        num_az = horizon_alt.shape[0]
        az_step = 2.0 * math.pi / num_az

    accumulators = {}
    daytime_steps = 0
    total_steps = max(1, len(times))

    for i, t_str in enumerate(times):
        if (i & 15) == 0:
            if is_canceled_cb and is_canceled_cb():
                return None
            if progress_cb:
                progress_cb(100.0 * i / total_steps)

        ghi_h = float(ghi[i])
        dni_h = float(dni[i])
        dhi_h = float(dhi[i])

        ts_end = dt.datetime.strptime(t_str, "%Y-%m-%dT%H:%M")
        ts_mid = ts_end - dt.timedelta(minutes=30)
        key = period_key(ts_mid, aggregation)

        if key not in accumulators:
            accumulators[key] = np.zeros_like(slope_rad, dtype=np.float32)

        if ghi_h <= 0.0 and dni_h <= 0.0 and dhi_h <= 0.0:
            continue

        zenith, sun_az, doy = solar_position_utc(ts_mid, lat, lon)
        cos_z = math.cos(zenith)
        if cos_z <= 0.01:
            continue

        daytime_steps += 1
        sin_z = math.sin(zenith)
        sun_alt = 0.5 * math.pi - zenith

        cos_theta = cos_z * cos_beta + sin_z * sin_beta * np.cos(sun_az - aspect_rad)
        cos_theta_pos = np.maximum(0.0, cos_theta)

        if use_horizon:
            idx_f = (sun_az / az_step) % num_az
            i0 = int(idx_f)
            i1 = (i0 + 1) % num_az
            w = idx_f - i0
            h_angle = (1.0 - w) * horizon_alt[i0] + w * horizon_alt[i1]
            lit_mask = np.clip((sun_alt - h_angle) / 0.0093 + 0.5, 0.0, 1.0)
        else:
            lit_mask = 1.0

        i_ext = 1367.0 * (1.0 + 0.033 * math.cos(2.0 * math.pi * doy / 365.0))
        ai = max(0.0, min(1.0, dni_h / i_ext))
        rb = cos_theta_pos / max(cos_z, 0.0872)

        poa_direct = dni_h * cos_theta_pos * lit_mask
        poa_diffuse = dhi_h * (ai * rb * lit_mask + (1.0 - ai) * effective_sky_view)
        poa_ground = ghi_h * albedo * ground_view

        accumulators[key] += ((poa_direct + poa_diffuse + poa_ground) * 0.001).astype(np.float32)

    if progress_cb:
        progress_cb(100.0)

    for k in accumulators:
        accumulators[k][~valid_mask] = -9999.0

    elapsed = time.perf_counter() - t0
    if log_cb:
        mode_txt = "z zacienieniem" if use_horizon else "bez zacienienia"
        log_cb(
            f"Obliczono {daytime_steps} kroków dziennych w {len(accumulators)} okresach "
            f"({aggregation}, {mode_txt}) w {elapsed:.2f} s."
        )

    return accumulators


def save_single_band_tif(arr, valid_mask, gt, proj, out_tif, description):
    rows, cols = arr.shape
    out = np.where(valid_mask, arr, -9999.0).astype(np.float32)
    driver = gdal.GetDriverByName("GTiff")
    ds = driver.Create(
        out_tif,
        cols,
        rows,
        1,
        gdal.GDT_Float32,
        options=["COMPRESS=DEFLATE", "TILED=YES"],
    )
    ds.SetGeoTransform(gt)
    ds.SetProjection(proj)
    band = ds.GetRasterBand(1)
    band.SetDescription(description)
    band.SetNoDataValue(-9999.0)
    band.WriteArray(out)
    band.FlushCache()
    ds = None


def save_raster_and_stats(
    accumulators,
    slope_rad,
    valid_mask,
    gt,
    proj,
    resx,
    resy,
    out_tif,
    out_csv=None,
    out_zonal_csv=None,
    id_mask=None,
    features_info=None,
    manual_area_override_m2=None,
):
    """Zapisuje wynikowy GeoTIFF oraz opcjonalnie globalną i strefową tabelę CSV."""
    keys = list(accumulators.keys())
    rows, cols = slope_rad.shape

    driver = gdal.GetDriverByName("GTiff")
    ds = driver.Create(
        out_tif,
        cols,
        rows,
        len(keys),
        gdal.GDT_Float32,
        options=["COMPRESS=DEFLATE", "TILED=YES"],
    )
    ds.SetGeoTransform(gt)
    ds.SetProjection(proj)

    px_area_horiz = resx * resy
    roof_terrain_mask = valid_mask & (slope_rad <= math.radians(60.0))
    px_area_sloped = px_area_horiz / np.maximum(np.cos(slope_rad), 0.5)

    stats_rows = []
    zonal_rows = []

    for idx, key in enumerate(keys, start=1):
        arr = accumulators[key]
        band = ds.GetRasterBand(idx)
        band.SetDescription(key)
        band.SetNoDataValue(-9999.0)
        band.WriteArray(arr)
        band.FlushCache()

        vals = arr[valid_mask]
        if vals.size == 0:
            mean_v = std_v = min_v = max_v = sum_horiz = sum_roof = area_horiz = 0.0
        else:
            mean_v = float(np.mean(vals))
            std_v = float(np.std(vals))
            min_v = float(np.min(vals))
            max_v = float(np.max(vals))
            if manual_area_override_m2 is not None and manual_area_override_m2 > 0:
                area_horiz = float(manual_area_override_m2)
                sum_horiz = mean_v * area_horiz
                sum_roof = sum_horiz
            else:
                area_horiz = float(vals.size * px_area_horiz)
                sum_horiz = float(np.sum(vals) * px_area_horiz)
                sum_roof = float(np.sum(arr[roof_terrain_mask] * px_area_sloped[roof_terrain_mask]))

        stats_rows.append(
            {
                "okres": key,
                "piksele_wazne": int(vals.size),
                "powierzchnia_m2": round(area_horiz, 2),
                "srednia_kWh_m2": round(mean_v, 3),
                "odch_std_kWh_m2": round(std_v, 3),
                "min_kWh_m2": round(min_v, 3),
                "max_kWh_m2": round(max_v, 3),
                "suma_rzut_poziomy_kWh": round(sum_horiz, 2),
                "suma_dachy_teren_kWh": round(sum_roof, 2),
            }
        )

        if out_zonal_csv and id_mask is not None and features_info:
            for feat_idx, label, _wkt, orig_area in features_info:
                f_mask = valid_mask & (id_mask == feat_idx)
                f_vals = arr[f_mask]
                if f_vals.size == 0:
                    continue
                f_mean = float(np.mean(f_vals))
                f_std = float(np.std(f_vals))
                f_min = float(np.min(f_vals))
                f_max = float(np.max(f_vals))

                if manual_area_override_m2 is not None and manual_area_override_m2 > 0:
                    f_area = float(manual_area_override_m2)
                    f_sum_h = f_mean * f_area
                    f_sum_r = f_sum_h
                else:
                    f_area = float(orig_area) if (orig_area and orig_area > 0) else float(f_vals.size * px_area_horiz)
                    f_sum_h = float(np.sum(f_vals) * px_area_horiz)
                    f_roof = f_mask & roof_terrain_mask
                    f_sum_r = float(np.sum(arr[f_roof] * px_area_sloped[f_roof]))

                zonal_rows.append(
                    {
                        "obiekt_id": feat_idx,
                        "nazwa_obiektu": label,
                        "okres": key,
                        "piksele_wazne": int(f_vals.size),
                        "powierzchnia_m2": round(f_area, 2),
                        "srednia_kWh_m2": round(f_mean, 3),
                        "odch_std_kWh_m2": round(f_std, 3),
                        "min_kWh_m2": round(f_min, 3),
                        "max_kWh_m2": round(f_max, 3),
                        "suma_rzut_poziomy_kWh": round(f_sum_h, 2),
                        "suma_dachy_teren_kWh": round(f_sum_r, 2),
                    }
                )

    ds = None

    if out_csv and stats_rows:
        with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(stats_rows[0].keys()), delimiter=";")
            writer.writeheader()
            writer.writerows(stats_rows)

    if out_zonal_csv and zonal_rows:
        with open(out_zonal_csv, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(zonal_rows[0].keys()), delimiter=";")
            writer.writeheader()
            writer.writerows(zonal_rows)

    vmin = stats_rows[0]["min_kWh_m2"] if stats_rows else 0.0
    vmax = stats_rows[0]["max_kWh_m2"] if stats_rows else 1.0
    return stats_rows, zonal_rows, vmin, vmax
