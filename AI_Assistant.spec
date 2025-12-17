# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_all

# Step 1: Auto-detect the current environment's site-packages path
env_path = os.path.dirname(sys.executable)
site_packages = os.path.join(env_path, 'Lib', 'site-packages')

packages_to_include = [
    'chainlit',
    'uvicorn',
    'starlette',
    'httpx',
    'anyio',
]

# Step 2: Collect files and folders from current directory
datas = []
binaries = []

# Include all directories and files in current directory
for item in os.listdir('.'):
    # Skip build/dist folders and Python cache
    if item in ['dist', 'build', '__pycache__', 'venv', 'env', '.git', '.vscode', '.idea']:
        continue
    
    # Skip the spec file itself and .pyc files
    if item.endswith(('.spec', '.pyc', '.pyo', '.pyd')):
        continue
    
    item_path = os.path.join('.', item)
    
    # If it's a directory, add the whole directory
    if os.path.isdir(item_path):
        # Include hidden folders only if they're .chainlit or .files
        if item.startswith('.') and item not in ['.chainlit', '.files']:
            continue
        # Add directory and all its contents
        datas.append((item_path, item))
    # If it's a file, add it to root
    elif os.path.isfile(item_path):
        datas.append((item_path, '.'))

# Step 3: Add external packages using collect_all for complete collection
for pkg in packages_to_include:
    try:
        # collect_all gets data files, binaries, and hidden imports
        pkg_datas, pkg_binaries, pkg_hiddenimports = collect_all(pkg)
        datas += pkg_datas
        binaries += pkg_binaries
        print(f"✅ Successfully collected package: {pkg}")
    except Exception as e:
        # Fallback to manual collection
        source = os.path.join(site_packages, pkg)
        if os.path.exists(source):
            datas.append((source, pkg))
            print(f"✅ Manually collected package: {pkg}")
        else:
            print(f"⚠️ Warning: {pkg} not found. Skipping.")

# Step 4: Create Analysis
a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        '3c22db458360489351e4__mypyc',
        'chainlit',
        'chainlit.server',
        'chainlit.config',
        'chainlit.socket',
        'uvicorn',
        'uvicorn.logging',
        'uvicorn.loops',
        'uvicorn.loops.auto',
        'uvicorn.protocols',
        'uvicorn.protocols.http',
        'uvicorn.protocols.http.auto',
        'uvicorn.protocols.websockets',
        'uvicorn.protocols.websockets.auto',
        'uvicorn.lifespan',
        'uvicorn.lifespan.on',
        'starlette',
        'starlette.routing',
        'starlette.middleware',
        'httpx',
        'anyio',
        'anyio._backends._asyncio',
        'multiprocessing',
        'PySide6',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

# Step 5: EXE — not onefile
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AI_Assistant',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico',
)

# Step 6: COLLECT — output to dist directory (recommended)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='AI_Assistant',
    distpath='dist',  # ✅ Output to dist directory (standard practice)
)
