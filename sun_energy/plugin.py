# -*- coding: utf-8 -*-
import os
try:
    from qgis.PyQt.QtGui import QAction, QIcon
except ImportError:
    from qgis.PyQt.QtGui import QIcon
    from qgis.PyQt.QtWidgets import QAction

from .core.i18n import get_saved_language, tr
from .gui.main_dialog import SunEnergyDialog


class SunEnergyPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.dialog = None

    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icon.svg")
        lang = get_saved_language()
        self.action = QAction(
            QIcon(icon_path),
            tr("action_title", lang),
            self.iface.mainWindow(),
        )
        self.action.setToolTip(tr("action_tooltip", lang))
        self.action.triggered.connect(self.run)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToRasterMenu("&Sun Energy", self.action)

    def _on_language_changed(self, lang):
        if self.action is not None:
            self.action.setText(tr("action_title", lang))
            self.action.setToolTip(tr("action_tooltip", lang))

    def unload(self):
        if self.action is not None:
            self.iface.removePluginRasterMenu("&Sun Energy", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None

    def run(self):
        if self.dialog is None:
            self.dialog = SunEnergyDialog(self.iface, parent=self.iface.mainWindow())
            self.dialog.language_changed.connect(self._on_language_changed)
        self.dialog.refresh_layers()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
