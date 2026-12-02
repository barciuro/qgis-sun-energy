# -*- coding: utf-8 -*-
import math

import numpy as np

try:
    from osgeo import gdal, ogr, osr
    gdal.UseExceptions()
    ogr.UseExceptions()
except ImportError:
    gdal = ogr = osr = None


def get_epsg_wkt(epsg_code):
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(int(epsg_code))
    return srs.ExportToWkt()


def is_crs_geographic(crs_wkt):
    srs = osr.SpatialReference()
    srs.ImportFromWkt(crs_wkt)
    return bool(srs.IsGeographic())


def transform_point(x, y, src_wkt, dst_epsg=4326):
    src = osr.SpatialReference()
    src.ImportFromWkt(src_wkt)
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

    dst = osr.SpatialReference()
    dst.ImportFromEPSG(int(dst_epsg))
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

    ct = osr.CoordinateTransformation(src, dst)
    tx, ty, _ = ct.TransformPoint(float(x), float(y))
    return tx, ty


def bbox_to_wgs84(bbox, crs_wkt):
    """Przelicza BBOX (xmin, ymin, xmax, ymax) z dowolnego CRS (WKT) na (west, south, east, north) w EPSG:4326."""
    xmin, ymin, xmax, ymax = bbox
    corners = [
        (xmin, ymin),
        (xmin, ymax),
        (xmax, ymin),
        (xmax, ymax),
        (0.5 * (xmin + xmax), ymin),
        (0.5 * (xmin + xmax), ymax),
        (xmin, 0.5 * (ymin + ymax)),
        (xmax, 0.5 * (ymin + ymax)),
    ]
    lons = []
    lats = []
    for x, y in corners:
        lon, lat = transform_point(x, y, crs_wkt, dst_epsg=4326)
        lons.append(lon)
        lats.append(lat)
    return (min(lons), min(lats), max(lons), max(lats))


def bbox_center_to_wgs84(bbox, crs_wkt):
    """Przelicza środek dowolnego BBOX z podanego CRS (WKT) na (lat, lon) w WGS84."""
    cx = 0.5 * (bbox[0] + bbox[2])
    cy = 0.5 * (bbox[1] + bbox[3])
    lon, lat = transform_point(cx, cy, crs_wkt, dst_epsg=4326)
    return lat, lon


def choose_metric_epsg_for_wgs84(lat, lon):
    """Dla Polski wybiera EPSG:2180 (PUWG 1992), dla reszty świata lokalną strefę UTM."""
    if 48.5 <= lat <= 55.2 and 13.8 <= lon <= 24.5:
        return 2180
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return (32600 + zone) if lat >= 0.0 else (32700 + zone)


def compute_crop_window(gt, rows, cols, target_bbox):
    """Wyznacza wycinek (r0, r1, c0, c1) i nowy GeoTransform dla target_bbox."""
    xmin, ymin, xmax, ymax = target_bbox
    c0 = max(0, int(round((xmin - gt[0]) / gt[1])))
    c1 = min(cols, int(round((xmax - gt[0]) / gt[1])))
    r0 = max(0, int(round((ymax - gt[3]) / gt[5])))
    r1 = min(rows, int(round((ymin - gt[3]) / gt[5])))

    if c1 <= c0 or r1 <= r0:
        return 0, rows, 0, cols, gt

    new_gt = (
        gt[0] + c0 * gt[1],
        gt[1],
        gt[2],
        gt[3] + r0 * gt[5],
        gt[4],
        gt[5],
    )
    return r0, r1, c0, c1, new_gt


def warp_and_clip_dsm(src_dsm_path, target_bbox, target_crs_wkt, out_tif_path, resolution_m=None):
    """
    Reprojektuje (jeśli trzeba) i przycina lokalny raster DSM do target_bbox w układzie metrycznym.
    """
    opts = {
        "format": "GTiff",
        "dstSRS": target_crs_wkt,
        "resampleAlg": gdal.GRA_Bilinear,
        "creationOptions": ["COMPRESS=DEFLATE", "TILED=YES"],
    }
    if target_bbox is not None:
        opts["outputBounds"] = list(target_bbox)
    if resolution_m is not None and resolution_m > 0:
        opts["xRes"] = float(resolution_m)
        opts["yRes"] = float(resolution_m)

    warp_options = gdal.WarpOptions(**opts)
    ds = gdal.Warp(out_tif_path, src_dsm_path, options=warp_options)
    if ds is None:
        raise RuntimeError(f"Nie udało się przetworzyć rastra DSM: {src_dsm_path}")
    ds = None
    return out_tif_path


def load_dsm_and_compute_terrain(tif_path):
    """Wczytuje raster DSM oraz wylicza nachylenie (rad) i ekspozycję (rad, 0=N, 90=E, 180=S)."""
    ds = gdal.Open(tif_path, gdal.GA_ReadOnly)
    if ds is None:
        raise RuntimeError(f"Nie można otworzyć pliku rastra DSM: {tif_path}")

    band = ds.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    raw_dtype = band.DataType
    z = band.ReadAsArray().astype(np.float32)
    if raw_dtype == gdal.GDT_Byte and float(np.nanmax(z)) == 255.0:
        ds = None
        raise RuntimeError(
            "Wczytany raster wysokościowy ma typ 8-bit Byte z obcięciem wartości na 255 m "
            "(nie jest to prawidłowy numeryczny DSM/DEM Float32)."
        )
    gt = ds.GetGeoTransform()
    proj = ds.GetProjection()
    ds = None

    resx = abs(gt[1])
    resy = abs(gt[5])
    if resx <= 0 or resy <= 0:
        raise RuntimeError("Nieprawidłowa rozdzielczość piksela w rastrze DSM.")

    valid_mask = np.isfinite(z)
    if nodata is not None:
        valid_mask &= (z != nodata)
    valid_mask &= (z > -500.0) & (z < 9000.0)

    if not np.any(valid_mask):
        raise RuntimeError("Raster DSM nie zawiera poprawnych pikseli wysokościowych w wybranym zasięgu.")

    fill_val = float(np.nanmedian(z[valid_mask]))
    z_clean = np.where(valid_mask, z, fill_val).astype(np.float32)

    if z_clean.shape[0] < 2 or z_clean.shape[1] < 2:
        slope_rad = np.zeros_like(z_clean, dtype=np.float32)
        aspect_rad = np.zeros_like(z_clean, dtype=np.float32)
    else:
        dz_dsouth = np.gradient(z_clean, resy, axis=0)
        dz_deast = np.gradient(z_clean, resx, axis=1)
        slope_rad = np.arctan(np.hypot(dz_deast, dz_dsouth)).astype(np.float32)
        aspect_rad = (np.arctan2(-dz_deast, dz_dsouth) % (2.0 * np.pi)).astype(np.float32)

    return z_clean, slope_rad, aspect_rad, valid_mask, gt, proj, resx, resy


def create_constant_terrain_grid(bbox, resolution_m, crs_wkt, slope_deg, aspect_deg):
    """Tworzy siatkę rastrową o stałym nachyleniu i ekspozycji (tryb parametrów ręcznych)."""
    xmin, ymin, xmax, ymax = bbox
    resx = float(resolution_m)
    resy = float(resolution_m)
    cols = max(1, int(math.ceil((xmax - xmin) / resx)))
    rows = max(1, int(math.ceil((ymax - ymin) / resy)))

    max_dim = 4000
    if cols > max_dim or rows > max_dim:
        scale = max(cols / max_dim, rows / max_dim)
        resx *= scale
        resy *= scale
        cols = max(1, int(math.ceil((xmax - xmin) / resx)))
        rows = max(1, int(math.ceil((ymax - ymin) / resy)))

    gt = (xmin, resx, 0.0, ymax, 0.0, -resy)
    slope_rad = np.full((rows, cols), math.radians(float(slope_deg)), dtype=np.float32)
    aspect_rad = np.full((rows, cols), math.radians(float(aspect_deg) % 360.0), dtype=np.float32)
    valid_mask = np.ones((rows, cols), dtype=bool)
    return slope_rad, aspect_rad, valid_mask, gt, crs_wkt, resx, resy


def rasterize_features_to_id_mask(features_info, crs_wkt, gt, rows, cols):
    """
    Rasteryzuje listę obiektów poligonowych [(idx_1based, label, wkt, orig_area), ...]
    na macierz int32 o wymiarach (rows, cols). Wartość 0 = poza obiektami.
    """
    mem_drv = ogr.GetDriverByName("Memory")
    vec_ds = mem_drv.CreateDataSource("mem_features")
    srs = osr.SpatialReference()
    srs.ImportFromWkt(crs_wkt)
    layer = vec_ds.CreateLayer("mask", srs=srs, geom_type=ogr.wkbGeometryCollection)
    layer.CreateField(ogr.FieldDefn("fid_idx", ogr.OFTInteger))

    layer_defn = layer.GetLayerDefn()
    for feat_idx, _label, wkt, _area in features_info:
        geom = ogr.CreateGeometryFromWkt(wkt)
        if geom is None:
            continue
        feat = ogr.Feature(layer_defn)
        feat.SetField("fid_idx", int(feat_idx))
        feat.SetGeometry(geom)
        layer.CreateFeature(feat)
        feat = None

    rast_drv = gdal.GetDriverByName("MEM")
    rast_ds = rast_drv.Create("", cols, rows, 1, gdal.GDT_Int32)
    rast_ds.SetGeoTransform(gt)
    rast_ds.SetProjection(crs_wkt)
    band = rast_ds.GetRasterBand(1)
    band.Fill(0)

    gdal.RasterizeLayer(
        rast_ds,
        [1],
        layer,
        options=["ATTRIBUTE=fid_idx", "ALL_TOUCHED=TRUE"],
    )
    id_mask = band.ReadAsArray().astype(np.int32)
    rast_ds = None
    vec_ds = None
    return id_mask
