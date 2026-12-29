# -*- coding: utf-8 -*-
"""Desktop and Sidecar share the version in the plugin manifest."""

import json

from app.paths import AppPaths


_manifest = json.loads((AppPaths.discover().bundle_dir / "plugin.json").read_text(encoding="utf-8"))
__version__ = _manifest["version"]
VERSION = __version__

APP_NAME = _manifest["displayName"]
APP_NAME_EN = "Roxy Antigravity Pet"
