# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（macOS .app / 通用 one-dir）。

用法：
    pyinstaller packaging/crm.spec --noconfirm

产物：dist/CRM.app（macOS）或 dist/CRM/（其它平台）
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
    'werkzeug.middleware.proxy_fix',
]

# 这些库在运行时动态读取自己的数据文件（拼音词典、docx 模板、Excel 样式），
# 只靠静态分析会漏，必须整包收集。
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
    # 打包版不需要测试与 GUI 工具包，去掉能小不少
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
    console=False,          # 双击不弹终端窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='CRM',
)

app = BUNDLE(
    coll,
    name='CRM.app',
    icon=os.path.join(ROOT, 'CRM.app', 'Contents', 'Resources', 'AppIcon.icns'),
    bundle_identifier='com.yuzhongxian.crm',
    version='1.0.0',
    info_plist={
        'CFBundleName': 'CRM',
        'CFBundleDisplayName': 'CRM 客户关系管理系统',
        'CFBundleShortVersionString': '1.0.0',
        'CFBundleVersion': '1.0.0',
        'LSMinimumSystemVersion': '11.0',
        'NSHighResolutionCapable': True,
        'LSApplicationCategoryType': 'public.app-category.business',
    },
)
