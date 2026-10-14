from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules


root = Path(SPECPATH)
hiddenimports = collect_submodules("webview") + collect_submodules("uvicorn")

a = Analysis(
    [str(root / "desktop.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "app" / "static"), "app/static")],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # All ML runtimes are independent sidecars launched from .venv. Keeping
    # their CUDA/scientific stacks out of the desktop shell preserves a small,
    # fast executable and prevents duplicate model memory.
    excludes=["tkinter", "torch", "transformers", "accelerate", "safetensors", "pandas", "sklearn", "scipy", "xgboost", "joblib", "narwhals"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="IALP",
    icon=str(root / "app" / "static" / "ialp-icon.ico"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)
