#!/bin/bash
# 首次打开：去掉「来自互联网」的隔离标记（否则 macOS 会拦），然后启动 CRM
cd "$(dirname "$0")" || exit 1

if [ -d "CRM.app" ]; then
  xattr -dr com.apple.quarantine CRM.app 2>/dev/null
  open CRM.app
else
  osascript -e 'display alert "找不到 CRM.app" message "请确认本文件与 CRM.app 放在同一个文件夹里。"'
fi
