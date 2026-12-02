# Sun Energy – QGIS Plugin

**Sun Energy** is a native, zero-dependency QGIS plugin (compatible with **QGIS 3.22+** / PyQt5 and **QGIS 4.x** / PyQt6) for calculating Plane-of-Array (POA) solar energy potential rasters (**kWh/m²**) and tabular statistics (**kWh**) for raster (DSM/DEM), polygon, and point areas worldwide.

> 🇵🇱 **Wersja polska** znajduje się poniżej ([przejdź do opisu po polsku](#-sun-energy--wtyczka-qgis)).

---

## Key Features

- **Zero external dependencies:** Uses only libraries bundled with QGIS (`NumPy`, `GDAL/OGR/OSR`, `SQLite3`). No manual `pip` installations required.
- **Flexible Area of Interest (AOI):** Supports project raster layers (DSM/DEM), polygon layers (all or selected features), point layers (with configurable buffer radius), or the current QGIS map canvas extent.
- **Automatic Elevation Data Retrieval:**
  - **Poland (GUGiK WCS):** High-resolution NMPT (DSM: roofs, buildings, trees) and NMT (DTM: bare terrain) in `EPSG:2180`, with automatic `DescribeCoverage` format detection (Float32 GeoTIFF) and tiling for large areas.
  - **Global 30 m models (no API key required):** ALOS World 3D (`AW3D30` DSM), `SRTM GL1` (60°S–60°N), and Copernicus DEM `GLO-30` (DSM) via public S3/COG (`/vsicurl/` + local fallback & caching), plus optional OpenTopography REST API key support.
  - **Local DSM / Manual mode:** Use any local elevation raster or specify constant slope, aspect, and area manually.
- **Atmospheric Irradiance (`Open-Meteo`):** Fetches hourly `GHI`, `DNI`, and `DHI` in `best_match` mode (ECMWF IFS + ERA5 / ERA5-Land) from the Open-Meteo Historical Weather API, with local SQLite caching.
- **Resilient Networking (v1.2.3):** Built-in 5-attempt retry mechanism (`core/http_utils.py`) with `Connection: close`, progressive backoff, live status logging, and instant cancellation support across GUGiK WCS, Open-Meteo, and Global DEM modules.
- **Topographic Shading & Sky View Factor (SVF):** Optional horizon-angle ray-casting and sloped-surface SVF calculation (Dozier & Frew, 1990) with automatic spatial buffering to eliminate edge effects.
- **Solar Modeling & Aggregation:** Spencer (1971) solar position geometry and Hay–Davies (1980) anisotropic POA transposition with Liu & Jordan (1960) ground-reflected irradiance. Streaming computation supports `total`, `year`, `month`, `week`, `day`, and `hour` aggregation exported as compressed GeoTIFF + global and per-feature CSV statistics.
- **Bilingual Interface:** Instant **PL / ENG** UI language switcher persisted in QGIS settings.

---

## Installation

### From ZIP archive (recommended)
1. Download the latest release archive (`sun_energy_v1.2.4.zip`) from the [**Releases**](https://github.com/barciuro/qgis-sun-energy/releases) section.
2. In QGIS, open **Plugins → Manage and Install Plugins… → Install from ZIP**.
3. Select the downloaded `.zip` file and click **Install Plugin**.
4. Restart QGIS if upgrading from an earlier version.

### From source (GitHub)
Copy the `sun_energy/` directory into your QGIS profile plugins folder:
- **Windows:** `%APPDATA%\QGIS\QGIS4\profiles\default\python\plugins\` (or `QGIS3`)
- **Linux:** `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`
- **macOS:** `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`

Then enable **Sun Energy** in **Plugins → Manage and Install Plugins… → Installed**.

---

## Quick Start

1. Click the **Sun Energy** icon on the QGIS toolbar (or open **Raster → Sun Energy**).
2. **Section 1 (Area of interest):** Choose a raster/polygon/point layer or the current map canvas extent.
3. **Section 2 (Terrain geometry):** Select an online elevation source (GUGiK NMPT/NMT, ALOS AW3D30, SRTM GL1, Copernicus GLO-30), a local DSM layer, or manual slope/aspect parameters.
4. **Section 3 (Time period & shading):** Pick an archival date range (Open-Meteo Archive API has a ~5-day lag), aggregation interval, albedo, and optional shading/SVF settings.
5. **Section 4 (Outputs):** Choose an output folder and base filename, then click **Calculate potential**.

---

## Methodology & References

- **Solar position:** Spencer, J. W. (1971). *Fourier series representation of the position of the Sun*. Search, 2(5), 172; Duffie, J. A., & Beckman, W. A. (2013). *Solar Engineering of Thermal Processes* (4th ed.). Wiley.
- **POA transposition:** Hay, J. E., & Davies, J. A. (1980). *Calculation of the solar radiation incident on an inclined surface*; Liu, B. Y. H., & Jordan, R. C. (1960). *Solar Energy*, 4(3), 1–19.
- **Horizon & SVF:** Dozier, J., & Frew, J. (1990). *Rapid calculation of terrain parameters for radiation modeling from digital elevation data*. IEEE TGRS, 28(5), 963–969.
- **Weather data:** Zippenfenig, P. (2023). *Open-Meteo.com Weather API* (ECMWF ERA5 / ERA5-Land / IFS).
- **Elevation datasets:** GUGiK (Poland) WCS NMPT/NMT; ALOS World 3D (Tadono et al., 2014); SRTM GL1 (Farr et al., 2007); Copernicus DEM GLO-30 (ESA, 2024).

---

## Authors & AI Contributors

### Project Author
**Bartłomiej Szypuła**

Responsible for the project concept, scientific and technical decisions, project development, verification and final implementation.

### AI Development Contributor
**Gemini 4 Neon**

AI-assisted contribution:
- Project architecture and conceptual design
- Python code development and implementation
- Algorithm design and optimization
- Debugging and troubleshooting
- Technical documentation

### Acknowledgements

This project was developed by Bartłomiej Szypuła with assistance from Gemini 4 Neon, a generative AI model.

AI-generated suggestions, code and materials were reviewed, tested and integrated by the project author, who retains responsibility for the final implementation.

The AI model is acknowledged as a supporting tool, not as a human author, legal person or owner of the project.

---

## Author & License

- **Author:** Bartłomiej Szypuła (`bartlomiej.szypula@us.edu.pl`)
- **License:** GNU General Public License v3.0 (see [`LICENSE`](LICENSE))

---

# 🇵🇱 Sun Energy – Wtyczka QGIS

**Sun Energy** to natywna wtyczka dla **QGIS 3.22+** (PyQt5) oraz **QGIS 4.x** (PyQt6), działająca bez dodatkowych zależności zewnętrznych (`zero-dependency`), służąca do wyznaczania rastrów potencjału energii słonecznej na płaszczyźnie nachylonej POA (**kWh/m²**) oraz tabel statystycznych (**kWh**) dla obszarów rastrowych (DSM/NMPT), poligonowych i punktowych na całym świecie.

### Główne możliwości
- **Brak zewnętrznych bibliotek:** wykorzystuje wyłącznie wbudowane moduły QGIS (`NumPy`, `GDAL/OGR/OSR`, `SQLite3`).
- **Automatyczne pobieranie danych wysokościowych:**
  - **Polska (GUGiK WCS):** NMPT (dachy, budynki, drzewa) i NMT (powierzchnia terenu) w układzie `EPSG:2180`, z automatycznym wykrywaniem formatu Float32 GeoTIFF i kafelkowaniem dużych obszarów.
  - **Globalne modele 30 m (bez klucza API):** ALOS World 3D (`AW3D30` DSM), `SRTM GL1` oraz Copernicus DEM `GLO-30` (z opcjonalnym wsparciem klucza OpenTopography API).
  - **Własny raster DSM / tryb ręczny:** możliwość użycia lokalnego modelu wysokościowego lub ręcznego wpisania nachylenia, ekspozycji i powierzchni.
- **Dane atmosferyczne Open-Meteo (`best_match`):** godzinowe promieniowanie `GHI`, `DNI`, `DHI` (ECMWF IFS + ERA5/ERA5-Land) z lokalnym cache SQLite.
- **Odporność sieciowa (v1.2.3):** automatyczne ponawianie połączeń (5 prób) z nagłówkiem `Connection: close`, podglądem statusu w QGIS i natychmiastowym anulowaniem.
- **Zacienienie i SVF:** opcjonalny moduł wyznaczania kątów horyzontu oraz współczynnika widoczności nieba (Sky View Factor) z automatycznym buforem krawędziowym.
- **Agregacja czasowa i statystyki:** suma całkowita, lata, miesiące, tygodnie, dni lub godziny — eksport do GeoTIFF (z paletą *Inferno*) oraz tabel CSV (globalnych i strefowych dla obiektów wektorowych).
- **Dwujęzyczny interfejs:** wbudowany przełącznik języka **PL / ENG**.

### Instalacja w QGIS
1. Pobierz archiwum `sun_energy_v1.2.4.zip` z sekcji [**Releases**](https://github.com/barciuro/qgis-sun-energy/releases).
2. W QGIS wybierz **Wtyczki → Zarządzaj wtyczkami → Zainstaluj z pliku ZIP** i wskaż pobrany plik.
3. Po aktualizacji z poprzedniej wersji **zrestartuj QGIS**.

### Autor i licencja
- **Autor:** Bartłomiej Szypuła (`bartlomiej.szypula@us.edu.pl`)
- **Licencja:** GNU General Public License v3.0 (szczegóły w pliku [`LICENSE`](LICENSE)).
