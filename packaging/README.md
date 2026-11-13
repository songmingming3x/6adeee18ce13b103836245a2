# 打包说明（macOS / Windows 一键安装包）

目标：给朋友一个压缩包，解压双击就能用，**对方电脑不需要装 Python**。

原理：用 PyInstaller 把 Python 解释器、Flask、以及本项目的代码/模板/静态文件一起打进
一个「自带运行时」的包里；数据仍然写在用户目录（`~/Library/Application Support/CRM`
或 `%APPDATA%\CRM`），所以升级程序不会丢数据。

## 目录

| 文件 | 用途 |
| --- | --- |
| `launcher.py` | 打包入口：选端口 → 起本地服务 → 自动开浏览器；检测到已在运行就直接开浏览器 |
| `crm.spec` | macOS 打包配置（输出 `CRM.app`） |
| `crm-windows.spec` | Windows 打包配置（输出 `CRM\CRM.exe`） |
| `build_macos.sh` | macOS 一键构建，产出 `dist/CRM-macOS.zip` |
| `build_windows.bat` | Windows 一键构建，产出 `dist/CRM-Windows.zip` |
| `使用说明*.txt` | 随包发给朋友的使用文档 |
| `首次打开.command` | macOS 首次打开用：清掉 quarantine 标记后再启动 |
| `AppIcon.ico` | Windows 图标（由 `CRM.app/Contents/Resources/AppIcon.icns` 转换） |

## macOS 构建

```bash
bash packaging/build_macos.sh
```

产物：

```
dist/CRM.app                 自带 Python 的应用包（约 30MB）
dist/CRM-macOS.zip           发给朋友的压缩包（含使用说明，约 15MB）
```

构建环境默认复用 `/tmp/crm_build`，可用 `VENV=/path/to/venv` 覆盖。
脚本会自动装依赖和 PyInstaller，不需要手动准备。

注意事项：

- **架构**：在 Apple 芯片上打出来的包只能在 Apple 芯片的 Mac 上跑；要给 Intel Mac 用，
  需要在 Intel 机器（或 `arch -x86_64` 的 Python）上再打一次。
- **签名**：没有开发者证书，包是「未签名」的，对方第一次打开要右键 →「打开」放行一次，
  或直接双击包里的 `首次打开.command`。
- 首次启动（系统扫描新 App）可能要 10 秒左右，之后 1~2 秒。

## Windows 构建（两种方式）

Windows 包**不需要 Windows 机器**：用「Windows 嵌入式 Python + Windows wheel + NSIS」在本机交叉构建。

### 方式 A：交叉构建安装包（推荐，已产出 dist/CRM-Setup-Windows-x64.exe）

```bash
# 需要 makensis（NSIS 编译器）；macOS 可用 brew install makensis
NSISDIR=$(brew --prefix)/share/nsis bash packaging/windows/build_installer.sh
```

脚本会：下载 `python-3.11.9-embed-amd64.zip`（阿里云镜像）→ 用 pip 拉 `win_amd64/cp311` 的
wheel（版本与 macOS 包一致）→ 组装成 `payload/`（`python/` + `app/` + `start-console.bat`）
→ 编译 [installer.nsi](windows/installer.nsi) → 输出：

- `dist/CRM-Setup-Windows-x64.exe`：双击安装向导（用户级安装、桌面/开始菜单快捷方式、
  卸载程序、自动启动）
- `dist/CRM-Windows-portable.zip`：免安装版，解压双击 `start-console.bat`（备用）

### 方式 B：在 Windows 上打（PyInstaller）

```bat
packaging\build_windows.bat
```

产物 `dist\CRM-Windows.zip`（单目录 + CRM.exe）。注意 PyInstaller 不能交叉编译，
这条路径必须真的在 Windows 上跑。

### 安装包内部结构（方式 A）

```
payload/
  python/                 嵌入式 Python 3.11（含 site-packages、lxml/sqlalchemy 的 .pyd）
  app/                    app.py / models.py / config.py / blueprints / templates / static / launcher.py
  使用说明.txt
  start-console.bat       排错用：带控制台启动，能看到报错
```

安装到 `%LOCALAPPDATA%\Programs\CRM`，数据仍然在 `%APPDATA%\CRM`（卸载默认保留）。

## 升级发布流程

1. 改代码；
2. 需要时更新 `CFBundleShortVersionString`（`crm.spec`）与版本号；
3. 重新跑构建脚本；
4. 把 zip 发给朋友，对方退出旧版、替换 App/文件夹即可 —— 数据不受影响。

## 已知限制

- 服务只监听 `127.0.0.1`，同一局域网的其他设备访问不了（要多人用需另做部署方案）。
- 同时只允许一个实例（第二个实例检测到端口已有 CRM 会直接打开浏览器）。
- 端口默认 5001，被占用自动顺延到 5002–5020。
