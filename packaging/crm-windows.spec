# -*- mode: python ; coding: utf-8 -*-
"""Windows 打包配置（PyInstaller 只能在 Windows 上打 Windows 包）。

在 Windows 上执行：
    启动项目\\Windows-打包.bat

产物：dist\\CRM-Windows.zip
"""

import os

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))

datas = [
    (os.path.join(ROOT, 'templates'), 'templates'),
    (os.path.join(ROOT, 'static'), 'static'),
]
binaries = []
hiddenimports = [
    'blueprints',
    'blueprints.common',
    'blueprints.pages',
    'blueprints.customers',
    'blueprints.products',
    'blueprints.orders',
    'blueprints.contracts',
    'blueprints.members',
    'blueprints.finance',
    'blueprints.team',
    'blueprints.operations',
    'blueprints.dashboard',
    'sqlalchemy.dialects.sqlite',
    'werkzeug.serving',
]

for pkg in ('pypinyin', 'docx', 'openpyxl'):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [os.path.join(ROOT, 'packaging', 'launcher.py')],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'tests', 'pytest', '_pytest', 'pydoc_data'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CRM',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(ROOT, 'packaging', 'AppIcon.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='CRM',
)
