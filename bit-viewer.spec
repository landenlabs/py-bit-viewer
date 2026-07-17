# -*- mode: python ; coding: utf-8 -*-

import re
from pathlib import Path

_version_src = Path('version.py').read_text()
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', _version_src).group(1)

a = Analysis(
    ['bit-viewer.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('icon.png', '.'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # requirements.txt pins PyQt5; PyQt6 is only a runtime fallback in code.
    # PyInstaller can't bundle both bindings, so exclude the unused one.
    excludes=['PyQt6'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='bit-viewer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='bit-viewer',
)
app = BUNDLE(
    coll,
    name='bit-viewer.app',
    icon='icon.icns',
    bundle_identifier='com.landenlabs.bitviewer',
    version=VERSION,
    info_plist={
        'CFBundleShortVersionString': VERSION,
        'CFBundleVersion': VERSION,
        'CFBundleDisplayName': 'Bit Viewer',
        'CFBundleName': 'bit-viewer',
        'CFBundleGetInfoString': f'Bit Viewer {VERSION}, © 2026 LanDen Labs',
        'NSHumanReadableCopyright': '© 2026 LanDen Labs',
        'NSHighResolutionCapable': True,
        'LSApplicationCategoryType': 'public.app-category.developer-tools',
    },
)
