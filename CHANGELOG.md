# Changelog

All notable changes to the **Sun Energy** QGIS plugin are documented in this file.

## [1.2.5] - 2026-12-05
### Security & Changed
- Replaced `xml.etree.ElementTree` with native `qgis.PyQt.QtXml.QDomDocument` (namespace-safe, PyQt5/PyQt6 compatible) in `core/global_dem.py` and `core/gugik_wcs.py` (Bandit `B405`/`B314`).
- Restricted HTTP requests in `core/http_utils.py` to `http`/`https` schemes via a dedicated `HTTPHandler`/`HTTPSHandler` opener instead of `urllib.request.urlopen` (Bandit `B310`).
- Replaced all bare `try/except Exception: pass` blocks with explicit exception handling or diagnostic logging across `core/` and `gui/main_dialog.py` (Bandit `B110`).

## [1.2.4] - 2026-12-02
### Changed
- Registered the plugin action under the QGIS **Raster** menu (`addPluginToRasterMenu` / `removePluginRasterMenu`) to match `category=Raster` in `metadata.txt`.
- Added the `changelog` field to `metadata.txt` for the official QGIS Plugin Repository (`plugins.qgis.org`).

## [1.2.3] - 2026-12-02
### Added
- Shared HTTP retry utility (`core/http_utils.py`) with 5 automatic retry attempts, progressive backoff (`2s -> 4s -> 6s -> 10s`), `Connection: close` header, live QGIS status logging (`connection`, `close`, `wait`, failure), and cancelable wait intervals.
- Integrated 5-attempt retry handling across all network modules: `core/gugik_wcs.py`, `core/open_meteo.py`, and `core/global_dem.py` (plus `GDAL_HTTP_MAX_RETRY=5` for `/vsicurl/`).
- Cancellation callback (`is_canceled_cb`) forwarded from `core/task.py` to Open-Meteo requests.

## [1.2.2] - 2026-11-27
### Changed
- Updated author contact metadata and English plugin description in `metadata.txt`.

## [1.2.1] - 2026-11-26
### Changed
- Updated plugin author metadata and bilingual (PL/ENG) descriptions.

## [1.2.0] - 2026-11-26
### Added
- Built-in real-time **PL / ENG** interface language switcher (`core/i18n.py`) with persistence in `QgsSettings`.

## [1.1.3] - 2026-11-25
### Fixed
- GUGiK WCS Float32 GeoTIFF format detection via `DescribeCoverage` and `/vsimem/` inspection to prevent 8-bit Byte (0–255) height clipping, plus WCS 2.0.1 fallback.

## [1.1.2] - 2026-11-25
### Added
- Pre-flight output directory write permission checks and automatic unique filename numbering (`_2`, `_3`, ...) to prevent Windows file-lock errors.

## [1.1.1] - 2026-11-25
### Added
- Full **QGIS 4.x / PyQt6** compatibility (`supportsQt6=True`, `qgisMaximumVersion=4.99`) while preserving QGIS 3.22+ (PyQt5) support.

## [1.1.0] - 2026-11-25
### Added
- Global 30 m elevation model support: ALOS World 3D (`AW3D30`), `SRTM GL1`, and Copernicus DEM `GLO-30` (via public S3/COG and optional OpenTopography API key).
