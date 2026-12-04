# -*- coding: utf-8 -*-
import os
import urllib.parse

from qgis.core import (
    QgsApplication,
    QgsColorRampShader,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsMapLayerProxyModel,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsSettings,
    QgsSingleBandPseudoColorRenderer,
    QgsStyle,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtCore import QDate, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import get_saved_language, save_language, tr
from ..core.task import SunEnergyTask
from ..core.terrain_utils import choose_metric_epsg_for_wgs84

try:
    from qgis.core import Qgis
except ImportError:
    Qgis = None


def _echo_mode_password_on_edit():
    if hasattr(QLineEdit, "EchoMode"):
        return QLineEdit.EchoMode.PasswordEchoOnEdit
    return QLineEdit.PasswordEchoOnEdit


def _msgbox_yes_no():
    if hasattr(QMessageBox, "StandardButton"):
        return QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
    return QMessageBox.Yes, QMessageBox.No


def _layer_filter_flags():
    if hasattr(QgsMapLayerProxyModel, "Filter"):
        f = QgsMapLayerProxyModel.Filter
        return f.RasterLayer, f.PolygonLayer, f.PointLayer
    if Qgis is not None and hasattr(Qgis, "LayerFilter"):
        f = Qgis.LayerFilter
        return f.RasterLayer, f.PolygonLayer, f.PointLayer
    return (
        QgsMapLayerProxyModel.RasterLayer,
        QgsMapLayerProxyModel.PolygonLayer,
        QgsMapLayerProxyModel.PointLayer,
    )


def _is_point_geometry(layer):
    if Qgis is not None and hasattr(Qgis, "GeometryType"):
        return layer.geometryType() == Qgis.GeometryType.Point
    return layer.geometryType() == QgsWkbTypes.PointGeometry


ONLINE_DEM_SOURCES = [
    ("GUGIK_NMPT", "src_GUGIK_NMPT", "gugik", [0.5, 1.0, 2.0, 5.0], 1.0, 80.0),
    ("GUGIK_NMT", "src_GUGIK_NMT", "gugik", [0.5, 1.0, 2.0, 5.0], 1.0, 80.0),
    ("AW3D30", "src_AW3D30", "global_dem", [15.0, 30.0, 60.0, 90.0], 30.0, 1000.0),
    ("SRTMGL1", "src_SRTMGL1", "global_dem", [15.0, 30.0, 60.0, 90.0], 30.0, 1000.0),
    ("COP30", "src_COP30", "global_dem", [15.0, 30.0, 60.0, 90.0], 30.0, 1000.0),
]

AGG_KEYS = [
    ("total", "agg_total"),
    ("year", "agg_year"),
    ("month", "agg_month"),
    ("week", "agg_week"),
    ("day", "agg_day"),
    ("hour", "agg_hour"),
]

LANG_BTN_STYLE = """
QPushButton {
    padding: 3px 10px;
    border: 1px solid #9aa5b1;
    border-radius: 4px;
    background-color: #f4f6f8;
    color: #334155;
    font-weight: normal;
}
QPushButton:checked {
    background-color: #1d4ed8;
    border-color: #1e40af;
    color: #ffffff;
    font-weight: bold;
}
QPushButton:hover:!checked {
    background-color: #e2e8f0;
}
"""


class SunEnergyDialog(QDialog):
    language_changed = pyqtSignal(str)

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.active_task = None
        self._last_online_mode = None
        self.lang = get_saved_language()
        self.setMinimumWidth(610)
        self._build_ui()
        self._connect_signals()
        self._retranslate_ui()
        self._populate_resolutions_for_source()
        self.refresh_layers()
        self._update_ui_state()

    def _t(self, key, **kwargs):
        return tr(key, self.lang, **kwargs)

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(9)

        # PASEK JĘZYKA: przełącznik PL / ENG
        top_bar = QHBoxLayout()
        top_bar.addStretch()
        self.lbl_lang = QLabel()
        self.btn_lang_pl = QPushButton("PL")
        self.btn_lang_en = QPushButton("ENG")
        for btn in (self.btn_lang_pl, self.btn_lang_en):
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setStyleSheet(LANG_BTN_STYLE)

        self.bg_lang = QButtonGroup(self)
        self.bg_lang.setExclusive(True)
        self.bg_lang.addButton(self.btn_lang_pl)
        self.bg_lang.addButton(self.btn_lang_en)
        if self.lang == "en":
            self.btn_lang_en.setChecked(True)
        else:
            self.btn_lang_pl.setChecked(True)

        top_bar.addWidget(self.lbl_lang)
        top_bar.addWidget(self.btn_lang_pl)
        top_bar.addWidget(self.btn_lang_en)
        main_layout.addLayout(top_bar)

        # SEKCJA 1: OBSZAR ZAINTERESOWANIA
        self.gb_area = QGroupBox()
        area_layout = QGridLayout(self.gb_area)

        self.rb_layer_input = QRadioButton()
        self.rb_canvas_input = QRadioButton()
        self.rb_layer_input.setChecked(True)

        self.bg_area = QButtonGroup(self)
        self.bg_area.addButton(self.rb_layer_input)
        self.bg_area.addButton(self.rb_canvas_input)

        self.cmb_input_layer = QgsMapLayerComboBox()
        f_rast, f_poly, f_pt = _layer_filter_flags()
        self.cmb_input_layer.setFilters(f_rast | f_poly | f_pt)

        self.chk_selected_only = QCheckBox()
        self.lbl_point_buf = QLabel()
        self.spn_point_buf = QDoubleSpinBox()
        self.spn_point_buf.setRange(1.0, 5000.0)
        self.spn_point_buf.setValue(30.0)
        self.spn_point_buf.setSingleStep(10.0)

        area_layout.addWidget(self.rb_layer_input, 0, 0, 1, 2)
        area_layout.addWidget(self.cmb_input_layer, 1, 0, 1, 2)
        area_layout.addWidget(self.chk_selected_only, 2, 0)

        buf_row = QHBoxLayout()
        buf_row.addWidget(self.lbl_point_buf)
        buf_row.addWidget(self.spn_point_buf)
        area_layout.addLayout(buf_row, 2, 1)

        area_layout.addWidget(self.rb_canvas_input, 3, 0, 1, 2)
        main_layout.addWidget(self.gb_area)

        # SEKCJA 2: RZEŹBA TERENU
        self.gb_terrain = QGroupBox()
        terrain_layout = QVBoxLayout(self.gb_terrain)

        self.rb_online = QRadioButton()
        self.rb_dsm = QRadioButton()
        self.rb_manual = QRadioButton()
        self.rb_online.setChecked(True)

        self.bg_terrain = QButtonGroup(self)
        self.bg_terrain.addButton(self.rb_online)
        self.bg_terrain.addButton(self.rb_dsm)
        self.bg_terrain.addButton(self.rb_manual)

        self.w_online = QWidget()
        online_vbox = QVBoxLayout(self.w_online)
        online_vbox.setContentsMargins(20, 0, 0, 0)
        online_vbox.setSpacing(6)

        src_row = QHBoxLayout()
        self.lbl_source = QLabel()
        src_row.addWidget(self.lbl_source)
        self.cmb_online_source = QComboBox()
        for code, tr_key, _mode, _res_list, _def_res, _def_shade in ONLINE_DEM_SOURCES:
            self.cmb_online_source.addItem(self._t(tr_key), code)
        src_row.addWidget(self.cmb_online_source, 1)

        self.lbl_resolution = QLabel()
        src_row.addWidget(self.lbl_resolution)
        self.cmb_online_res = QComboBox()
        src_row.addWidget(self.cmb_online_res)
        online_vbox.addLayout(src_row)

        self.w_ot_key = QWidget()
        ot_row = QHBoxLayout(self.w_ot_key)
        ot_row.setContentsMargins(0, 0, 0, 0)
        self.lbl_ot_key = QLabel()
        self.txt_ot_key = QLineEdit()
        self.txt_ot_key.setEchoMode(_echo_mode_password_on_edit())
        saved_key = QgsSettings().value("sun_energy/opentopo_api_key", "", type=str)
        if saved_key:
            self.txt_ot_key.setText(saved_key)
        ot_row.addWidget(self.lbl_ot_key)
        ot_row.addWidget(self.txt_ot_key, 1)
        online_vbox.addWidget(self.w_ot_key)

        self.w_dsm = QWidget()
        dsm_row = QHBoxLayout(self.w_dsm)
        dsm_row.setContentsMargins(20, 0, 0, 0)
        self.lbl_dsm_layer = QLabel()
        dsm_row.addWidget(self.lbl_dsm_layer)
        self.cmb_dsm_layer = QgsMapLayerComboBox()
        self.cmb_dsm_layer.setFilters(f_rast)
        dsm_row.addWidget(self.cmb_dsm_layer, 1)

        self.w_manual = QWidget()
        man_grid = QGridLayout(self.w_manual)
        man_grid.setContentsMargins(20, 0, 0, 0)

        self.lbl_slope = QLabel()
        self.spn_slope = QDoubleSpinBox()
        self.spn_slope.setRange(0.0, 90.0)
        self.spn_slope.setValue(30.0)
        self.spn_slope.setSuffix(" °")

        self.lbl_aspect = QLabel()
        self.spn_aspect = QDoubleSpinBox()
        self.spn_aspect.setRange(0.0, 360.0)
        self.spn_aspect.setValue(180.0)

        self.chk_manual_area = QCheckBox()
        self.spn_manual_area = QDoubleSpinBox()
        self.spn_manual_area.setRange(0.1, 1e9)
        self.spn_manual_area.setValue(50.0)
        self.spn_manual_area.setDecimals(2)

        man_grid.addWidget(self.lbl_slope, 0, 0)
        man_grid.addWidget(self.spn_slope, 0, 1)
        man_grid.addWidget(self.lbl_aspect, 0, 2)
        man_grid.addWidget(self.spn_aspect, 0, 3)
        man_grid.addWidget(self.chk_manual_area, 1, 0, 1, 2)
        man_grid.addWidget(self.spn_manual_area, 1, 2, 1, 2)

        terrain_layout.addWidget(self.rb_online)
        terrain_layout.addWidget(self.w_online)
        terrain_layout.addWidget(self.rb_dsm)
        terrain_layout.addWidget(self.w_dsm)
        terrain_layout.addWidget(self.rb_manual)
        terrain_layout.addWidget(self.w_manual)
        main_layout.addWidget(self.gb_terrain)

        # SEKCJA 3: OKRES CZASU I ZACIENIENIE
        self.gb_time = QGroupBox()
        time_layout = QGridLayout(self.gb_time)

        self.lbl_date_from = QLabel()
        self.dt_start = QDateEdit(QDate(2025, 6, 1))
        self.dt_start.setCalendarPopup(True)
        self.dt_start.setDisplayFormat("yyyy-MM-dd")

        self.lbl_date_to = QLabel()
        self.dt_end = QDateEdit(QDate(2025, 6, 30))
        self.dt_end.setCalendarPopup(True)
        self.dt_end.setDisplayFormat("yyyy-MM-dd")

        self.lbl_aggregation = QLabel()
        self.cmb_agg = QComboBox()
        for agg_code, tr_key in AGG_KEYS:
            self.cmb_agg.addItem(self._t(tr_key), agg_code)

        self.lbl_albedo = QLabel()
        self.spn_albedo = QDoubleSpinBox()
        self.spn_albedo.setRange(0.0, 1.0)
        self.spn_albedo.setSingleStep(0.05)
        self.spn_albedo.setValue(0.20)

        self.chk_use_cache = QCheckBox()
        self.chk_use_cache.setChecked(True)

        self.chk_shading = QCheckBox()
        self.chk_shading.setChecked(True)

        self.w_shade_opts = QWidget()
        shade_row = QHBoxLayout(self.w_shade_opts)
        shade_row.setContentsMargins(20, 0, 0, 0)
        self.lbl_shade_dist = QLabel()
        shade_row.addWidget(self.lbl_shade_dist)
        self.spn_shade_dist = QDoubleSpinBox()
        self.spn_shade_dist.setRange(10.0, 10000.0)
        self.spn_shade_dist.setValue(80.0)
        self.spn_shade_dist.setSingleStep(20.0)
        shade_row.addWidget(self.spn_shade_dist)

        self.lbl_shade_az = QLabel()
        shade_row.addWidget(self.lbl_shade_az)
        self.spn_shade_az = QSpinBox()
        self.spn_shade_az.setRange(12, 180)
        self.spn_shade_az.setValue(36)
        self.spn_shade_az.setSingleStep(12)
        shade_row.addWidget(self.spn_shade_az)

        self.chk_save_svf = QCheckBox()
        shade_row.addWidget(self.chk_save_svf)

        time_layout.addWidget(self.lbl_date_from, 0, 0)
        time_layout.addWidget(self.dt_start, 0, 1)
        time_layout.addWidget(self.lbl_date_to, 0, 2)
        time_layout.addWidget(self.dt_end, 0, 3)

        time_layout.addWidget(self.lbl_aggregation, 1, 0)
        time_layout.addWidget(self.cmb_agg, 1, 1)
        time_layout.addWidget(self.lbl_albedo, 1, 2)
        time_layout.addWidget(self.spn_albedo, 1, 3)

        time_layout.addWidget(self.chk_use_cache, 2, 0, 1, 4)
        time_layout.addWidget(self.chk_shading, 3, 0, 1, 4)
        time_layout.addWidget(self.w_shade_opts, 4, 0, 1, 4)
        main_layout.addWidget(self.gb_time)

        # SEKCJA 4: WYNIKI
        self.gb_out = QGroupBox()
        out_layout = QFormLayout(self.gb_out)

        dir_row = QHBoxLayout()
        default_dir = os.path.join(os.path.expanduser("~"), "sun_energy_wyniki")
        self.txt_out_dir = QLineEdit(default_dir)
        self.btn_browse = QPushButton()
        dir_row.addWidget(self.txt_out_dir, 1)
        dir_row.addWidget(self.btn_browse)

        self.txt_base_name = QLineEdit("sun_energy")
        self.chk_gen_table = QCheckBox()
        self.chk_gen_table.setChecked(True)
        self.chk_load_dem = QCheckBox()
        self.chk_load_dem.setChecked(False)

        self.lbl_out_dir = QLabel()
        self.lbl_base_name = QLabel()
        out_layout.addRow(self.lbl_out_dir, dir_row)
        out_layout.addRow(self.lbl_base_name, self.txt_base_name)
        out_layout.addRow(self.chk_gen_table)
        out_layout.addRow(self.chk_load_dem)
        main_layout.addWidget(self.gb_out)

        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_run = QPushButton()
        self.btn_run.setDefault(True)
        self.btn_cancel = QPushButton()
        self.btn_cancel.setEnabled(False)
        self.btn_close = QPushButton()
        btn_row.addWidget(self.btn_run)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_close)

        main_layout.addWidget(self.lbl_status)
        main_layout.addWidget(self.progress_bar)
        main_layout.addLayout(btn_row)

    def _connect_signals(self):
        self.btn_lang_pl.clicked.connect(lambda: self._set_language("pl"))
        self.btn_lang_en.clicked.connect(lambda: self._set_language("en"))

        self.rb_layer_input.toggled.connect(self._update_ui_state)
        self.rb_canvas_input.toggled.connect(self._update_ui_state)
        self.cmb_input_layer.layerChanged.connect(self._on_input_layer_changed)

        self.rb_online.toggled.connect(self._update_ui_state)
        self.rb_dsm.toggled.connect(self._update_ui_state)
        self.rb_manual.toggled.connect(self._update_ui_state)
        self.cmb_online_source.currentIndexChanged.connect(self._on_online_source_changed)
        self.chk_manual_area.toggled.connect(self._update_ui_state)
        self.chk_shading.toggled.connect(self._update_ui_state)

        self.btn_browse.clicked.connect(self._browse_dir)
        self.btn_run.clicked.connect(self._start_calculation)
        self.btn_cancel.clicked.connect(self._cancel_calculation)
        self.btn_close.clicked.connect(self.close)

    def _set_language(self, lang):
        if lang == self.lang:
            return
        self.lang = lang
        save_language(lang)
        self._retranslate_ui()
        self.language_changed.emit(lang)

    def _retranslate_ui(self):
        self.setWindowTitle(self._t("window_title"))
        self.lbl_lang.setText(self._t("lang_label"))

        # Sekcja 1
        self.gb_area.setTitle(self._t("sec1_title"))
        self.rb_layer_input.setText(self._t("rb_layer_input"))
        self.rb_canvas_input.setText(self._t("rb_canvas_input"))
        self.chk_selected_only.setText(self._t("chk_selected_only"))
        self.lbl_point_buf.setText(self._t("lbl_point_buf"))

        # Sekcja 2
        self.gb_terrain.setTitle(self._t("sec2_title"))
        self.rb_online.setText(self._t("rb_online"))
        self.rb_dsm.setText(self._t("rb_dsm"))
        self.rb_manual.setText(self._t("rb_manual"))
        self.lbl_source.setText(self._t("lbl_source"))
        self.lbl_resolution.setText(self._t("lbl_resolution"))
        for idx, (_code, tr_key, _mode, _res_list, _def_res, _def_shade) in enumerate(ONLINE_DEM_SOURCES):
            self.cmb_online_source.setItemText(idx, self._t(tr_key))
        self.lbl_ot_key.setText(self._t("lbl_ot_key"))
        self.txt_ot_key.setPlaceholderText(self._t("ph_ot_key"))
        self.lbl_dsm_layer.setText(self._t("lbl_dsm_layer"))
        self.lbl_slope.setText(self._t("lbl_slope"))
        self.lbl_aspect.setText(self._t("lbl_aspect"))
        self.spn_aspect.setSuffix(self._t("suffix_aspect"))
        self.chk_manual_area.setText(self._t("chk_manual_area"))

        # Sekcja 3
        self.gb_time.setTitle(self._t("sec3_title"))
        self.lbl_date_from.setText(self._t("lbl_date_from"))
        self.lbl_date_to.setText(self._t("lbl_date_to"))
        self.lbl_aggregation.setText(self._t("lbl_aggregation"))
        self.lbl_albedo.setText(self._t("lbl_albedo"))
        for idx, (_agg_code, tr_key) in enumerate(AGG_KEYS):
            self.cmb_agg.setItemText(idx, self._t(tr_key))
        self.chk_use_cache.setText(self._t("chk_use_cache"))
        self.chk_shading.setText(self._t("chk_shading"))
        self.lbl_shade_dist.setText(self._t("lbl_shade_dist"))
        self.lbl_shade_az.setText(self._t("lbl_shade_az"))
        self.chk_save_svf.setText(self._t("chk_save_svf"))

        # Sekcja 4
        self.gb_out.setTitle(self._t("sec4_title"))
        self.lbl_out_dir.setText(self._t("lbl_out_dir"))
        self.btn_browse.setText(self._t("btn_browse"))
        self.lbl_base_name.setText(self._t("lbl_base_name"))
        self.chk_gen_table.setText(self._t("chk_gen_table"))
        self.chk_load_dem.setText(self._t("chk_load_dem"))

        # Przyciski i status
        self.btn_run.setText(self._t("btn_run"))
        self.btn_cancel.setText(self._t("btn_cancel"))
        self.btn_close.setText(self._t("btn_close"))
        if self.active_task is None:
            self.lbl_status.setText(self._t("status_ready"))

    def _get_selected_online_meta(self):
        code = self.cmb_online_source.currentData()
        for entry in ONLINE_DEM_SOURCES:
            if entry[0] == code:
                return entry
        return ONLINE_DEM_SOURCES[0]

    def _populate_resolutions_for_source(self):
        _code, _tr_key, mode, res_list, def_res, def_shade = self._get_selected_online_meta()
        self.cmb_online_res.blockSignals(True)
        self.cmb_online_res.clear()
        def_idx = 0
        for idx, val in enumerate(res_list):
            txt = f"{val:g} m"
            self.cmb_online_res.addItem(txt, float(val))
            if abs(val - def_res) < 1e-6:
                def_idx = idx
        self.cmb_online_res.setCurrentIndex(def_idx)
        self.cmb_online_res.blockSignals(False)

        if self._last_online_mode != mode:
            self.spn_shade_dist.setValue(def_shade)
            self._last_online_mode = mode

    def _on_online_source_changed(self, _index):
        self._populate_resolutions_for_source()
        self._update_ui_state()

    def refresh_layers(self):
        layer = self.cmb_input_layer.currentLayer()
        if layer is None:
            self.rb_canvas_input.setChecked(True)
        else:
            self._on_input_layer_changed(layer)
        self._update_ui_state()

    def _on_input_layer_changed(self, layer):
        if isinstance(layer, QgsRasterLayer):
            self.cmb_dsm_layer.setLayer(layer)
            self.rb_dsm.setChecked(True)
        self._update_ui_state()

    def _update_ui_state(self):
        use_layer = self.rb_layer_input.isChecked()
        self.cmb_input_layer.setEnabled(use_layer)

        layer = self.cmb_input_layer.currentLayer() if use_layer else None
        is_vector = isinstance(layer, QgsVectorLayer)
        is_point = is_vector and _is_point_geometry(layer)

        self.chk_selected_only.setEnabled(is_vector and layer.selectedFeatureCount() > 0)
        if not self.chk_selected_only.isEnabled():
            self.chk_selected_only.setChecked(False)

        self.lbl_point_buf.setVisible(is_point)
        self.spn_point_buf.setVisible(is_point)

        online_checked = self.rb_online.isChecked()
        _code, _tr_key, online_mode, _res_list, _def_res, _def_shade = self._get_selected_online_meta()
        self.w_online.setEnabled(online_checked)
        self.w_ot_key.setVisible(online_mode == "global_dem")

        self.w_dsm.setEnabled(self.rb_dsm.isChecked())
        self.w_manual.setEnabled(self.rb_manual.isChecked())
        self.spn_manual_area.setEnabled(self.rb_manual.isChecked() and self.chk_manual_area.isChecked())

        has_dsm = not self.rb_manual.isChecked()
        self.chk_shading.setEnabled(has_dsm)
        self.w_shade_opts.setEnabled(has_dsm and self.chk_shading.isChecked())
        self.chk_load_dem.setEnabled(online_checked)

    def _browse_dir(self):
        chosen = QFileDialog.getExistingDirectory(
            self, self._t("browse_title"), self.txt_out_dir.text()
        )
        if chosen:
            self.txt_out_dir.setText(chosen)

    def _prepare_task_params(self):
        start_qdate = self.dt_start.date()
        end_qdate = self.dt_end.date()
        if end_qdate < start_qdate:
            raise ValueError(self._t("err_date_order"))

        out_dir = self.txt_out_dir.text().strip()
        if not out_dir:
            raise ValueError(self._t("err_no_out_dir"))
        base_name = self.txt_base_name.text().strip() or "sun_energy"

        online_code, _tr_key, online_mode, _res_list, _def_res, _def_shade = self._get_selected_online_meta()
        if self.rb_online.isChecked():
            terrain_mode = online_mode
        elif self.rb_dsm.isChecked():
            terrain_mode = "dsm"
        else:
            terrain_mode = "manual"

        ot_key = self.txt_ot_key.text().strip()
        QgsSettings().setValue("sun_energy/opentopo_api_key", ot_key)

        project = QgsProject.instance()
        transform_ctx = project.transformContext()

        input_layer = self.cmb_input_layer.currentLayer() if self.rb_layer_input.isChecked() else None
        if self.rb_layer_input.isChecked() and input_layer is None:
            raise ValueError(self._t("err_no_input_layer"))

        dsm_layer = self.cmb_dsm_layer.currentLayer() if terrain_mode == "dsm" else None
        if terrain_mode == "dsm" and (dsm_layer is None or not dsm_layer.isValid()):
            raise ValueError(self._t("err_invalid_dsm"))

        if terrain_mode == "gugik":
            target_crs = QgsCoordinateReferenceSystem("EPSG:2180")
        elif terrain_mode == "dsm" and not dsm_layer.crs().isGeographic():
            target_crs = dsm_layer.crs()
        else:
            src_crs = (
                input_layer.crs()
                if input_layer is not None
                else self.iface.mapCanvas().mapSettings().destinationCrs()
            )
            ext_tmp = input_layer.extent() if input_layer is not None else self.iface.mapCanvas().extent()
            c_pt = ext_tmp.center()
            ct_wgs = QgsCoordinateTransform(
                src_crs, QgsCoordinateReferenceSystem("EPSG:4326"), transform_ctx
            )
            wgs_pt = ct_wgs.transform(c_pt)
            if src_crs.isValid() and not src_crs.isGeographic() and src_crs.authid() != "EPSG:3857":
                target_crs = src_crs
            else:
                epsg_code = choose_metric_epsg_for_wgs84(wgs_pt.y(), wgs_pt.x())
                target_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg_code}")

        target_crs_wkt = target_crs.toWkt()
        features_info = []
        clip_dsm_to_bbox = True

        if not self.rb_layer_input.isChecked():
            canvas = self.iface.mapCanvas()
            canvas_crs = canvas.mapSettings().destinationCrs()
            ct = QgsCoordinateTransform(canvas_crs, target_crs, transform_ctx)
            ext = ct.transformBoundingBox(canvas.extent())
            target_bbox = (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum())

        elif isinstance(input_layer, QgsRasterLayer):
            ct = QgsCoordinateTransform(input_layer.crs(), target_crs, transform_ctx)
            ext = ct.transformBoundingBox(input_layer.extent())
            target_bbox = (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum())
            if terrain_mode == "dsm" and dsm_layer.id() == input_layer.id():
                clip_dsm_to_bbox = False

        elif isinstance(input_layer, QgsVectorLayer):
            ct = QgsCoordinateTransform(input_layer.crs(), target_crs, transform_ctx)
            is_point = _is_point_geometry(input_layer)
            pt_radius = float(self.spn_point_buf.value())

            feats = (
                input_layer.getSelectedFeatures()
                if self.chk_selected_only.isChecked()
                else input_layer.getFeatures()
            )
            name_field = None
            for fld in input_layer.fields():
                if fld.name().lower() in ("name", "nazwa", "id", "fid", "nr_dzialki", "identyfikator"):
                    name_field = fld.name()
                    break

            union_ext = None
            feat_prefix = self._t("feature_prefix")
            for idx, feat in enumerate(feats, start=1):
                geom = QgsGeometry(feat.geometry())
                if geom.isEmpty() or geom.isNull():
                    continue
                geom.transform(ct)
                if is_point:
                    orig_area = 0.0
                    geom = geom.buffer(pt_radius, 12)
                else:
                    orig_area = float(geom.area())

                label = str(feat[name_field]) if name_field is not None else f"{feat_prefix}_{feat.id()}"
                features_info.append((idx, label, geom.asWkt(), orig_area))

                g_bbox = geom.boundingBox()
                if union_ext is None:
                    union_ext = g_bbox
                else:
                    union_ext.combineExtentWith(g_bbox)

            if not features_info or union_ext is None:
                raise ValueError(self._t("err_no_geoms"))

            target_bbox = (
                union_ext.xMinimum(),
                union_ext.yMinimum(),
                union_ext.xMaximum(),
                union_ext.yMaximum(),
            )
        else:
            raise ValueError(self._t("err_unsupported_layer"))

        width_m = target_bbox[2] - target_bbox[0]
        height_m = target_bbox[3] - target_bbox[1]
        if width_m <= 0 or height_m <= 0:
            raise ValueError(self._t("err_zero_extent"))

        resolution_m = float(self.cmb_online_res.currentData() or 1.0)
        if terrain_mode in ("gugik", "global_dem"):
            est_px = (width_m / resolution_m) * (height_m / resolution_m)
            if est_px > 25_000_000:
                msg = self._t(
                    "warn_large_msg",
                    px_m=est_px / 1e6,
                    w=int(width_m),
                    h=int(height_m),
                    res=resolution_m,
                )
                btn_yes, btn_no = _msgbox_yes_no()
                reply = QMessageBox.question(
                    self,
                    self._t("warn_large_title"),
                    msg,
                    btn_yes | btn_no,
                    btn_no,
                )
                if reply != btn_yes:
                    return None

        settings_dir = QgsApplication.qgisSettingsDirPath()
        cache_db_path = os.path.join(settings_dir, "sun_energy_cache.sqlite")
        dem_cache_dir = os.path.join(settings_dir, "sun_energy_dem_cache")
        gugik_product = "NMT" if online_code == "GUGIK_NMT" else "NMPT"

        return {
            "lang": self.lang,
            "output_dir": out_dir,
            "base_name": base_name,
            "target_bbox": target_bbox,
            "target_crs_wkt": target_crs_wkt,
            "terrain_mode": terrain_mode,
            "gugik_product": gugik_product,
            "global_dem_model": online_code if terrain_mode == "global_dem" else None,
            "opentopo_api_key": ot_key,
            "dem_cache_dir": dem_cache_dir,
            "resolution_m": resolution_m,
            "dsm_path": dsm_layer.source() if dsm_layer is not None else None,
            "clip_dsm_to_bbox": clip_dsm_to_bbox,
            "manual_slope_deg": float(self.spn_slope.value()),
            "manual_aspect_deg": float(self.spn_aspect.value()),
            "use_manual_area": self.chk_manual_area.isChecked(),
            "manual_area_m2": float(self.spn_manual_area.value()),
            "features_info": features_info,
            "start_date": start_qdate.toString("yyyy-MM-dd"),
            "end_date": end_qdate.toString("yyyy-MM-dd"),
            "aggregation": self.cmb_agg.currentData(),
            "albedo": float(self.spn_albedo.value()),
            "use_cache": self.chk_use_cache.isChecked(),
            "cache_db_path": cache_db_path,
            "enable_shading": self.chk_shading.isChecked(),
            "shadow_max_dist_m": float(self.spn_shade_dist.value()),
            "shadow_azimuths": int(self.spn_shade_az.value()),
            "save_svf_raster": self.chk_save_svf.isChecked(),
            "generate_table": self.chk_gen_table.isChecked(),
            "load_downloaded_dem": self.chk_load_dem.isChecked(),
        }

    def _start_calculation(self):
        try:
            params = self._prepare_task_params()
            if params is None:
                return
        except Exception as err:
            QMessageBox.warning(self, self._t("err_cfg_title"), str(err))
            return

        self._set_running_state(True)
        self.progress_bar.setValue(0)
        self.lbl_status.setText(self._t("status_starting"))

        task = SunEnergyTask(params)
        task.progressChanged.connect(lambda p: self.progress_bar.setValue(int(p)))
        task.status_changed.connect(self.lbl_status.setText)
        task.finished_with_result.connect(self._on_task_finished)
        task.failed_with_error.connect(self._on_task_failed)

        self.active_task = task
        QgsApplication.taskManager().addTask(task)

    def _cancel_calculation(self):
        if self.active_task is not None:
            self.lbl_status.setText(self._t("status_canceling"))
            self.active_task.cancel()

    def _set_running_state(self, running):
        self.btn_run.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        self.btn_lang_pl.setEnabled(not running)
        self.btn_lang_en.setEnabled(not running)

    def _apply_inferno_style(self, layer, vmin, vmax):
        try:
            ramp = QgsStyle.defaultStyle().colorRamp("Inferno")
            if ramp is None or vmax <= vmin:
                return
            fcn = QgsColorRampShader(vmin, vmax)
            interp_type = None
            if Qgis is not None and hasattr(Qgis, "ShaderInterpolationMethod"):
                interp_type = Qgis.ShaderInterpolationMethod.Linear
            elif hasattr(QgsColorRampShader, "Type"):
                interp_type = QgsColorRampShader.Type.Interpolated
            else:
                interp_type = getattr(QgsColorRampShader, "Interpolated", None)
            if interp_type is not None:
                fcn.setColorRampType(interp_type)
            fcn.setSourceColorRamp(ramp)
            fcn.classifyColorRamp(10)
            shader = QgsRasterShader()
            shader.setRasterShaderFunction(fcn)
            renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
            layer.setRenderer(renderer)
            layer.triggerRepaint()
        except Exception:
            return

    def _load_csv_table(self, csv_path, layer_name):
        encoded = urllib.parse.quote(csv_path.replace("\\", "/"))
        uri = f"file:///{encoded.lstrip('/')}?delimiter=;&encoding=UTF-8&geomType=none"
        tbl = QgsVectorLayer(uri, layer_name, "delimitedtext")
        if tbl.isValid():
            QgsProject.instance().addMapLayer(tbl)

    def _on_task_finished(self, res):
        self._set_running_state(False)
        self.active_task = None
        self.progress_bar.setValue(100)

        if res.get("dsm_tif") and os.path.exists(res["dsm_tif"]):
            self.iface.addRasterLayer(
                res["dsm_tif"], res.get("dsm_label", self._t("lyr_dem_default"))
            )

        if res.get("svf_tif") and os.path.exists(res["svf_tif"]):
            self.iface.addRasterLayer(res["svf_tif"], self._t("lyr_svf"))

        shade_lbl = self._t("shade_on") if res.get("use_shading") else self._t("shade_off")
        layer_name = self._t("lyr_result", agg=res["aggregation"], shade=shade_lbl)
        rlayer = self.iface.addRasterLayer(res["out_tif"], layer_name)
        if rlayer is not None and rlayer.isValid():
            self._apply_inferno_style(rlayer, res["vmin"], res["vmax"])

        if res.get("out_csv") and os.path.exists(res["out_csv"]):
            self._load_csv_table(res["out_csv"], self._t("lyr_stats", agg=res["aggregation"]))

        if res.get("out_zonal_csv") and os.path.exists(res["out_zonal_csv"]):
            self._load_csv_table(res["out_zonal_csv"], self._t("lyr_objects", agg=res["aggregation"]))

        first = res["stats_rows"][0] if res.get("stats_rows") else None
        summary = self._t("done_header", path=res["out_tif"])
        if first:
            summary += self._t(
                "done_stats",
                period=first["okres"],
                mean=first["srednia_kWh_m2"],
                std=first["odch_std_kWh_m2"],
                min_v=first["min_kWh_m2"],
                max_v=first["max_kWh_m2"],
                sum_roof=first["suma_dachy_teren_kWh"],
            )
        self.lbl_status.setText(self._t("status_done"))
        QMessageBox.information(self, self._t("done_title"), summary)

    def _on_task_failed(self, err_msg):
        self._set_running_state(False)
        self.active_task = None
        self.lbl_status.setText(self._t("status_failed"))
        QMessageBox.critical(self, self._t("err_title"), err_msg[:1500])
