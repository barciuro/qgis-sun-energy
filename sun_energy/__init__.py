# -*- coding: utf-8 -*-
def classFactory(iface):
    from .plugin import SunEnergyPlugin
    return SunEnergyPlugin(iface)
