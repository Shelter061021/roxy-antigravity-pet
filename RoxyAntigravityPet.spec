# -*- mode: python ; coding: utf-8 -*-

forms = ("roxy_hat", "roxy_hatless", "roxy_neko")
datas = [
    ("assets", "assets"),
    ("icon.ico", "."),
    ("plugin.json", "."),
    ("LICENSE", "."),
    ("CREDITS.md", "."),
]
for form in forms:
    for directory in ("manifests", "processed/runtime"):
        path = f"{form}/{directory}"
        datas.append((path, path))

analysis = Analysis(["main.py"], datas=datas)
archive = PYZ(analysis.pure)
exe = EXE(
    archive,
    analysis.scripts,
    exclude_binaries=True,
    name="RoxyAntigravityPet",
    console=False,
    icon="icon.ico",
)
bundle = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    name="RoxyAntigravityPet",
)
