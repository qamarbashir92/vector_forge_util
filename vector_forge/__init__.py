"""VectorForge - QGIS plugin for field mapping/merge, spatial SQL and transforms."""


def classFactory(iface):  # noqa: N802 - QGIS API name
    from .plugin import VectorForgePlugin
    return VectorForgePlugin(iface)
