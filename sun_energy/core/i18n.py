# -*- coding: utf-8 -*-
try:
    from qgis.core import QgsSettings
except ImportError:
    QgsSettings = None

SUPPORTED_LANGUAGES = ("pl", "en")

TRANSLATIONS = {
    "pl": {
        # Plugin / Menu
        "action_title": "Sun Energy – Potencjał słoneczny",
        "action_tooltip": "Oblicz potencjał energii słonecznej (Open-Meteo + GUGiK / ALOS / SRTM / Copernicus / DSM)",
        "window_title": "Sun Energy – Potencjał energii słonecznej (v1.2.5)",
        "lang_label": "Język / Language:",

        # Section 1: Area
        "sec1_title": "1. Obszar zainteresowania",
        "rb_layer_input": "Warstwa z projektu (raster DSM, poligon lub punkt):",
        "rb_canvas_input": "Aktualny zasięg widoku mapy QGIS",
        "chk_selected_only": "Tylko zaznaczone obiekty",
        "lbl_point_buf": "Promień bufora wokół punktu [m]:",

        # Section 2: Terrain
        "sec2_title": "2. Rzeźba terenu (nachylenie i ekspozycja)",
        "rb_online": "Pobierz automatycznie model wysokościowy online (GUGiK / ALOS / SRTM / Copernicus)",
        "rb_dsm": "Użyj własnej warstwy rastrowej DSM / NMPT",
        "rb_manual": "Wpisz ręcznie nachylenie, ekspozycję i powierzchnię (bez DSM)",
        "lbl_source": "Źródło:",
        "lbl_resolution": "Rozdzielczość:",
        "lbl_ot_key": "Klucz OpenTopography API (opcjonalny):",
        "ph_ot_key": "Puste = pobieranie z publicznego S3/COG bez klucza",
        "lbl_dsm_layer": "Warstwa DSM:",
        "lbl_slope": "Nachylenie:",
        "lbl_aspect": "Ekspozycja:",
        "suffix_aspect": " ° (180=S)",
        "chk_manual_area": "Nadpisz powierzchnię [m²]:",

        # Online DEM source labels
        "src_GUGIK_NMPT": "Polska – GUGiK NMPT (dachy, budynki, drzewa)",
        "src_GUGIK_NMT": "Polska – GUGiK NMT (powierzchnia terenu)",
        "src_AW3D30": "Świat – ALOS World 3D 30m (AW3D30 – DSM)",
        "src_SRTMGL1": "Świat – SRTM GL1 30m (60°S–60°N)",
        "src_COP30": "Świat – Copernicus DEM GLO-30 (30m – DSM)",

        # Section 3: Time & Shading
        "sec3_title": "3. Okres obliczeń (Open-Meteo best_match) i zacienienie",
        "lbl_date_from": "Data od:",
        "lbl_date_to": "Data do:",
        "lbl_aggregation": "Agregacja:",
        "lbl_albedo": "Albedo:",
        "agg_total": "Suma za cały okres (1 kanał)",
        "agg_year": "Lata",
        "agg_month": "Miesiące",
        "agg_week": "Tygodnie",
        "agg_day": "Dni",
        "agg_hour": "Godziny",
        "chk_use_cache": "Użyj lokalnego cache Open-Meteo",
        "chk_shading": "Uwzględnij zacienienie i widoczność nieba (SVF) z DSM/DEM",
        "lbl_shade_dist": "Zasięg cieni [m]:",
        "lbl_shade_az": "Kierunki horyzontu:",
        "chk_save_svf": "Zapisz raster SVF",

        # Section 4: Outputs
        "sec4_title": "4. Wyniki",
        "lbl_out_dir": "Folder zapisu:",
        "btn_browse": "Przeglądaj...",
        "browse_title": "Wybierz folder zapisu wyników",
        "lbl_base_name": "Nazwa bazowa:",
        "chk_gen_table": "Generuj tabelę statystyk (CSV + wczytaj do QGIS)",
        "chk_load_dem": "Dodaj pobrany model wysokościowy (DSM/DEM) do projektu",

        # Status & Buttons
        "status_ready": "Gotowy do obliczeń.",
        "status_starting": "Uruchamianie zadania w tle...",
        "status_canceling": "Anulowanie zadania...",
        "status_done": "Obliczenia zakończone pomyślnie.",
        "status_failed": "Obliczenia przerwane / błąd.",
        "btn_run": "Oblicz potencjał",
        "btn_cancel": "Anuluj",
        "btn_close": "Zamknij",

        # Validation & Dialogs
        "err_cfg_title": "Sun Energy – błąd konfiguracji",
        "err_date_order": "Data końcowa nie może być wcześniejsza niż data początkowa.",
        "err_no_out_dir": "Podaj folder zapisu wyników.",
        "err_no_input_layer": "Wybierz warstwę wejściową albo przełącz na zasięg widoku mapy.",
        "err_invalid_dsm": "Wybierz poprawną warstwę rastrową DSM/NMPT.",
        "err_no_geoms": "Wybrana warstwa wektorowa nie zawiera poprawnych geometrii.",
        "err_unsupported_layer": "Nieobsługiwany typ warstwy wejściowej.",
        "err_zero_extent": "Wybrany obszar ma zerowy zasięg przestrzenny.",
        "warn_large_title": "Duży obszar analizy",
        "warn_large_msg": (
            "Obszar ma ok. {px_m:.1f} mln pikseli ({w}x{h} m przy rozdzielczości {res:g} m). "
            "Pobieranie i obliczenia mogą potrwać kilka minut.\n\nCzy chcesz kontynuować?"
        ),
        "feature_prefix": "Obiekt",

        # Results & Layer names
        "shade_on": "z zacienieniem",
        "shade_off": "bez zacienienia",
        "lyr_dem_default": "Model wysokościowy",
        "lyr_svf": "Sun Energy – Sky View Factor (SVF)",
        "lyr_result": "Sun Energy ({agg}, {shade}) [kWh/m2]",
        "lyr_stats": "Sun Energy – Statystyki ({agg})",
        "lyr_objects": "Sun Energy – Obiekty ({agg})",
        "done_title": "Sun Energy – Gotowe",
        "done_header": "Zakończono pomyślnie! Zapisano raster: {path}",
        "done_stats": (
            "\nOkres '{period}': średnia = {mean} kWh/m², "
            "odch. std. = {std} kWh/m², "
            "zakres = [{min_v} – {max_v}] kWh/m², "
            "suma (dachy/teren) = {sum_roof:,.1f} kWh."
        ),
        "err_title": "Sun Energy – Błąd",

        # Task messages
        "task_desc": "Sun Energy – Obliczanie potencjału słonecznego",
        "task_unique_name": "Wykryto istniejące pliki dla '{orig}' – zapis wyników pod nazwą '{new}'.",
        "task_fetch_gugik": "Pobieranie {product} z GUGiK WCS...",
        "task_fetch_global": "Pobieranie globalnego modelu {model}...",
        "task_prep_dsm": "Przygotowanie i analiza własnego modelu DSM...",
        "task_manual_grid": "Generowanie siatki z ręcznych parametrów nachylenia i ekspozycji...",
        "task_masking": "Tworzenie maski dla {count} obiektów wektorowych...",
        "task_no_overlap": "Brak wspólnych pikseli pomiędzy warstwą wektorową a modelem wysokościowym.",
        "task_shading": "Obliczanie mapy kątów horyzontu i Sky View Factor (SVF)...",
        "task_open_meteo": "Pobieranie modelu atmosferycznego Open-Meteo (best_match)...",
        "task_compute": "Obliczanie potencjału energii słonecznej dla pikseli...",
        "task_saving": "Zapisywanie rastra wynikowego i statystyk...",
        "task_canceled": "Obliczenia zostały anulowane przez użytkownika.",
        "task_unknown_err": "Wystąpił nieznany błąd podczas obliczeń.",
        "task_dir_not_writable": (
            "Brak uprawnień do zapisu w folderze '{out_dir}'. "
            "Wybierz inny folder lub podfolder (np. D:/sun_energy). Szczegóły: {err}"
        ),
    },
    "en": {
        # Plugin / Menu
        "action_title": "Sun Energy – Solar Potential",
        "action_tooltip": "Calculate solar energy potential (Open-Meteo + GUGiK / ALOS / SRTM / Copernicus / DSM)",
        "window_title": "Sun Energy – Solar Energy Potential (v1.2.5)",
        "lang_label": "Language / Język:",

        # Section 1: Area
        "sec1_title": "1. Area of interest",
        "rb_layer_input": "Project layer (DSM raster, polygon, or point):",
        "rb_canvas_input": "Current QGIS map canvas extent",
        "chk_selected_only": "Selected features only",
        "lbl_point_buf": "Point buffer radius [m]:",

        # Section 2: Terrain
        "sec2_title": "2. Terrain geometry (slope and aspect)",
        "rb_online": "Download elevation model online automatically (GUGiK / ALOS / SRTM / Copernicus)",
        "rb_dsm": "Use local DSM / elevation raster layer",
        "rb_manual": "Enter slope, aspect, and area manually (no DSM)",
        "lbl_source": "Source:",
        "lbl_resolution": "Resolution:",
        "lbl_ot_key": "OpenTopography API key (optional):",
        "ph_ot_key": "Empty = download from public S3/COG without API key",
        "lbl_dsm_layer": "DSM layer:",
        "lbl_slope": "Slope:",
        "lbl_aspect": "Aspect:",
        "suffix_aspect": " ° (180=S)",
        "chk_manual_area": "Override area [m²]:",

        # Online DEM source labels
        "src_GUGIK_NMPT": "Poland – GUGiK NMPT (DSM: roofs, buildings, trees)",
        "src_GUGIK_NMT": "Poland – GUGiK NMT (DTM: bare terrain)",
        "src_AW3D30": "Global – ALOS World 3D 30m (AW3D30 – DSM)",
        "src_SRTMGL1": "Global – SRTM GL1 30m (60°S–60°N)",
        "src_COP30": "Global – Copernicus DEM GLO-30 (30m – DSM)",

        # Section 3: Time & Shading
        "sec3_title": "3. Time period (Open-Meteo best_match) and shading",
        "lbl_date_from": "Start date:",
        "lbl_date_to": "End date:",
        "lbl_aggregation": "Aggregation:",
        "lbl_albedo": "Albedo:",
        "agg_total": "Total over period (1 band)",
        "agg_year": "Years",
        "agg_month": "Months",
        "agg_week": "Weeks",
        "agg_day": "Days",
        "agg_hour": "Hours",
        "chk_use_cache": "Use local Open-Meteo cache",
        "chk_shading": "Include shading and Sky View Factor (SVF) from DSM/DEM",
        "lbl_shade_dist": "Shadow range [m]:",
        "lbl_shade_az": "Horizon directions:",
        "chk_save_svf": "Save SVF raster",

        # Section 4: Outputs
        "sec4_title": "4. Outputs",
        "lbl_out_dir": "Output folder:",
        "btn_browse": "Browse...",
        "browse_title": "Select output folder",
        "lbl_base_name": "Base name:",
        "chk_gen_table": "Generate statistics table (CSV + load into QGIS)",
        "chk_load_dem": "Add downloaded elevation model (DSM/DEM) to project",

        # Status & Buttons
        "status_ready": "Ready to calculate.",
        "status_starting": "Starting background task...",
        "status_canceling": "Canceling task...",
        "status_done": "Calculation completed successfully.",
        "status_failed": "Calculation aborted / error.",
        "btn_run": "Calculate potential",
        "btn_cancel": "Cancel",
        "btn_close": "Close",

        # Validation & Dialogs
        "err_cfg_title": "Sun Energy – configuration error",
        "err_date_order": "End date cannot be earlier than start date.",
        "err_no_out_dir": "Please specify an output folder.",
        "err_no_input_layer": "Select an input layer or switch to the map canvas extent.",
        "err_invalid_dsm": "Please select a valid DSM/elevation raster layer.",
        "err_no_geoms": "The selected vector layer contains no valid geometries.",
        "err_unsupported_layer": "Unsupported input layer type.",
        "err_zero_extent": "The selected area has zero spatial extent.",
        "warn_large_title": "Large analysis area",
        "warn_large_msg": (
            "The area has approx. {px_m:.1f}M pixels ({w}x{h} m at {res:g} m resolution). "
            "Downloading and computation may take several minutes.\n\nDo you want to continue?"
        ),
        "feature_prefix": "Feature",

        # Results & Layer names
        "shade_on": "shaded",
        "shade_off": "unshaded",
        "lyr_dem_default": "Elevation model",
        "lyr_svf": "Sun Energy – Sky View Factor (SVF)",
        "lyr_result": "Sun Energy ({agg}, {shade}) [kWh/m2]",
        "lyr_stats": "Sun Energy – Statistics ({agg})",
        "lyr_objects": "Sun Energy – Features ({agg})",
        "done_title": "Sun Energy – Done",
        "done_header": "Completed successfully! Raster saved to: {path}",
        "done_stats": (
            "\nPeriod '{period}': mean = {mean} kWh/m², "
            "std dev = {std} kWh/m², "
            "range = [{min_v} – {max_v}] kWh/m², "
            "sum (roofs/terrain) = {sum_roof:,.1f} kWh."
        ),
        "err_title": "Sun Energy – Error",

        # Task messages
        "task_desc": "Sun Energy – Calculating solar potential",
        "task_unique_name": "Existing files found for '{orig}' – saving outputs as '{new}'.",
        "task_fetch_gugik": "Downloading {product} from GUGiK WCS...",
        "task_fetch_global": "Downloading global DEM {model}...",
        "task_prep_dsm": "Preparing and analyzing local DSM...",
        "task_manual_grid": "Generating grid from manual slope and aspect parameters...",
        "task_masking": "Creating mask for {count} vector features...",
        "task_no_overlap": "No overlapping pixels between vector layer and elevation model.",
        "task_shading": "Computing horizon angles and Sky View Factor (SVF)...",
        "task_open_meteo": "Downloading Open-Meteo atmospheric model (best_match)...",
        "task_compute": "Calculating pixel solar energy potential...",
        "task_saving": "Saving output raster and statistics...",
        "task_canceled": "Calculation was canceled by the user.",
        "task_unknown_err": "An unknown error occurred during calculation.",
        "task_dir_not_writable": (
            "No write permissions in folder '{out_dir}'. "
            "Choose another folder or subfolder (e.g. D:/sun_energy). Details: {err}"
        ),
    },
}


def get_saved_language():
    if QgsSettings is not None:
        try:
            lang = QgsSettings().value("sun_energy/language", "pl", type=str)
            if lang in SUPPORTED_LANGUAGES:
                return lang
        except Exception:
            return "pl"
    return "pl"


def save_language(lang):
    if lang not in SUPPORTED_LANGUAGES:
        lang = "pl"
    if QgsSettings is not None:
        try:
            QgsSettings().setValue("sun_energy/language", lang)
        except Exception:
            return False
    return True


def tr(key, lang="pl", **kwargs):
    table = TRANSLATIONS.get(lang, TRANSLATIONS["pl"])
    text = table.get(key, TRANSLATIONS["pl"].get(key, key))
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
