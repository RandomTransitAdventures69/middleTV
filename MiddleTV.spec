# PyInstaller spec for MiddleTV.
# Run: .venv/bin/pyinstaller --noconfirm --clean MiddleTV.spec
# This is an onedir executable distribution; it does not build a macOS .app.
# A Windows .exe must be built on Windows (PyInstaller does not cross-compile).

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None
root = Path(SPECPATH)

datas = [
    # Bundle only public defaults. Never ship user settings, media server
    # credentials, spotify tokens, profiles, or device-specific location data or ill find you and ddos you
    (str(root / 'config' / 'apps.json'), 'config'),
    (str(root / 'config' / 'facts.json'), 'config'),
    (str(root / 'faq'), 'faq'),
    (str(root / 'docs'), 'docs'),
    (str(root / 'wallpapers'), 'wallpapers'),
    (str(root / 'apps' / 'spotify' / 'web'), 'apps/spotify/web'),
]
for name in ('defaultUI.png', 'aeroplane.jpg', 'matrix.png', 'README.md'):
    p = root / name
    if p.exists():
        datas.append((str(p), '.'))

# The first-run wizard keeps its historical leading-space filename.
oobe_source = root / ' middletv_oobe_app.py'
if oobe_source.exists():
    datas.append((str(oobe_source), '.'))

binaries = []
hiddenimports = collect_submodules('apps') + collect_submodules('core') + [
    ' middletv_oobe_app',
    'PySide6.QtWebChannel',
    'PySide6.QtWebEngineCore',
    'PySide6.QtWebEngineWidgets',
    'PySide6.QtMultimedia',
    'PySide6.QtMultimediaWidgets',
    'PySide6.QtNetwork',
]

for pkg in ('PySide6',):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    ['main.py'],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MiddleTV',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MiddleTV',
)
