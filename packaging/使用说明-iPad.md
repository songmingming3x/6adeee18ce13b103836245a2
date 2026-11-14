# CRM 客户关系管理系统 · iPad 版使用说明

## 先说明一件重要的事

iPad 不能直接运行这套程序（它是 Python + SQLite 的服务器程序，苹果不允许 iPad 跑这种后台服务）。
所以这个包的实际形态是：

- **Mac 负责运行和数据存储**（服务监听局域网）；
- **iPad 通过 Safari 访问**，并「添加到主屏幕」，之后就像一个全屏 App 一样使用。

也就是说：**Mac 要开着、CRM 服务要运行**，iPad 才能用。数据始终只在 Mac 上，不会存到 iPad。

---

## 一、在 Mac 上打包（每次改完代码后执行）

在项目根目录打开「终端」，执行：

```bash
bash packaging/build_ipad.sh
```

产物：

```
dist/CRM-iPad/                 可直接运行的目录
dist/CRM-iPad-YYYYMMDD.zip     压缩包（发给使用者）
```

打包脚本不会把数据库打进 zip，所以可以放心转发代码包。

---

## 二、第一次启动（Mac 上）

1. 解压 `dist/CRM-iPad-YYYYMMDD.zip`，得到 `CRM-iPad` 文件夹。
2. 双击 `启动CRM-iPad.command`。
   - 如果系统提示「无法打开，因为来自身份不明的开发者」：右键该文件 →「打开」→ 再点「打开」。
   - 首次运行会自动创建 `.venv` 并安装依赖，**需要联网**，约 1~2 分钟。
3. 终端窗口会显示：

```
iPad 访问地址（iPad 与 Mac 需在同一个 Wi-Fi）：
   http://192.168.1.23:5001
本机访问：http://127.0.0.1:5001
```

4. Mac 浏览器会自动打开本机地址，说明服务已启动。

> 如果 macOS 弹出「是否允许 python 接受传入网络连接」，请点「允许」。

---

## 三、在 iPad 上安装成「App」

1. 确认 iPad 和 Mac 连接的是**同一个 Wi-Fi**。
2. 在 iPad 的 Safari 里打开终端显示的地址，例如 `http://192.168.1.23:5001`。
3. 点 Safari 右上角「分享」→「添加到主屏幕」→ 名称填「CRM」→「添加」。
4. 以后从桌面图标打开，就是全屏运行，没有 Safari 地址栏，外观与 App 一致。

> 注意：用微信/QQ 内置浏览器打开无法添加到主屏幕，必须用 Safari。

---

## 四、数据库在哪里（重点）

数据库固定放在 **Mac 的用户数据目录**，不在程序文件夹里，重装/升级程序都不会丢：

```
~/Library/Application Support/CRM/
├── crm.db          数据库（客户、订单、库存、合同、财务全部在这里）
├── crm.db-wal      数据库运行日志（SQLite 自动生成）
├── crm.db-shm      数据库共享内存（SQLite 自动生成）
├── secret_key      会话密钥
└── uploads/        上传的附件（合同扫描件等）
```

完整路径（可直接复制到 Finder 的「前往文件夹」）：

```
~/Library/Application Support/CRM/crm.db
```

### 备份数据库

先双击 `停止CRM-iPad.command` 停止服务，然后复制整个目录：

```bash
cp -R "$HOME/Library/Application Support/CRM" \
      "$HOME/Desktop/CRM-备份-$(date +%Y%m%d)"
```

### 换一台 Mac / 恢复数据

1. 在新 Mac 上先启动一次程序（会自动创建空的数据库）；
2. 停止服务；
3. 把旧 Mac 的整个 `~/Library/Application Support/CRM` 文件夹覆盖到新 Mac 的同一位置；
4. 重新启动。

> 只复制 `crm.db` 也能恢复，但建议连 `uploads/` 一起复制，否则合同附件会丢失。

---

## 五、日常使用

| 操作 | 方法 |
| --- | --- |
| 启动服务 | Mac 上双击 `启动CRM-iPad.command` |
| 停止服务 | Mac 上双击 `停止CRM-iPad.command` |
| iPad 打开 | 点桌面上的「CRM」图标（需 Mac 服务已启动） |
| 查看日志 | 程序目录下的 `.server.log` |
| 换端口 | 终端执行 `PORT=5050 ./启动CRM-iPad.command` |

Mac 休眠后 iPad 会连不上。建议在「系统设置 → 锁定屏幕 / 电池」里设置为插电时不自动休眠。

---

## 六、以后自己重新打包

只需要记住这一条命令（在项目根目录执行）：

```bash
bash packaging/build_ipad.sh
```

流程：

1. 修改代码；
2. 执行上面的命令；
3. 把新生成的 `dist/CRM-iPad-YYYYMMDD.zip` 发给使用者；
4. 对方解压后替换旧文件夹即可。**数据库在 `Application Support/CRM`，不受影响。**

> 程序目录里的 `.venv` 是本机首次运行时自动生成的，不要复制给别人（不同机器路径不兼容）。

---

## 七、常见问题

**iPad 显示「Safari 无法打开网页」**

- Mac 和 iPad 是否在同一 Wi-Fi（不能一个连公司 Wi-Fi、一个连手机热点）；
- Mac 上的 `启动CRM-iPad.command` 是否还在运行（终端里有没有报错）；
- 地址里的 IP 是否写对。Mac 换了网络后 IP 会变，重新看终端输出的地址；
- macOS 防火墙是否拦截：系统设置 → 网络 → 防火墙 → 允许 python 接受连接；
- 公司/酒店 Wi-Fi 可能开启「客户端隔离」，设备之间无法互访，换一个网络试试。

**iPad 打开后提示不安全 / 无法安装**

这是 HTTP 局域网地址，不是 HTTPS。Safari 可能提示「此连接非私人连接」，选择「继续访问」即可；添加到主屏幕不受影响。

**能不能不给 Mac 开机，iPad 单独用？**

不能。iPad 版只是把界面装到桌面，计算和数据库都在 Mac 上。如果确实需要脱离 Mac，需要另做原生 iOS 开发 + 云服务器部署，成本完全不同。

**安全提醒**

当前系统没有账号登录，同一 Wi-Fi 下的任何设备只要知道地址就能打开。请只在可信网络（家里/自己办公室）使用，不要把端口直接映射到公网。

---

## 八、文件结构（打包后）

```
CRM-iPad/
├── app.py / models.py / config.py / migrate.py
├── blueprints/          后端接口
├── templates/           页面模板
├── static/              样式、脚本、PWA 图标与 manifest
├── requirements.txt     Python 依赖
├── 启动CRM-iPad.command  Mac 启动脚本（监听 0.0.0.0）
├── 停止CRM-iPad.command  停止脚本
├── 使用说明.md           本文件
└── .venv/               首次运行时自动生成（不随包分发）
```
