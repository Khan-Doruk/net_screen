# PyInstaller recipe for the NetScreen desktop app (one folder, dist\NetScreen).
# Built by packaging\build.ps1; see the "Installer" section of app\README.md.
import os

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(ROOT, "app")
MODEL = os.path.join(APP, "model", "model.joblib")
if not os.path.isfile(MODEL):
    raise SystemExit(f"No model at {MODEL}: copy it from Drive first (app\\README.md, Model and demo recordings).")

a = Analysis(
    [os.path.join(APP, "netscreen_app.py")],
    pathex=[APP, os.path.join(ROOT, "models")],
    datas=[
        (os.path.join(APP, "ui"), "ui"),  # the built page (npm run build in app\web)
        (MODEL, "model"),
    ],
    # the model is a pickled scikit-learn forest: unpickling imports its modules by name
    hiddenimports=collect_submodules("sklearn", filter=lambda name: ".tests" not in name),
    # used only by the training side of models\netscreen.py, never by the app
    excludes=["tkinter", "nfstream", "xgboost", "torch", "IPython", "pytest", "scapy", "pyshark", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NetScreen",
    icon=os.path.join(SPECPATH, "netscreen.ico"),
    console=False,  # no console: the dashboard has its own window (pywebview), and what is printed goes to netscreen.log
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="NetScreen", upx=False)
