; CRM 客户关系管理系统 - Windows 安装包脚本（NSIS 3.x，可在 macOS/Linux 上交叉编译）
;
; 编译：
;   NSISDIR=<nsis>/share/nsis makensis -DPAYLOAD=/path/to/payload -DOUTFILE=CRM-Setup-x64.exe installer.nsi

Unicode true

!define PRODUCT_NAME      "CRM 客户关系管理系统"
!define PRODUCT_SHORT     "CRM"
!define PRODUCT_VERSION   "1.0.0"
!define PRODUCT_PUBLISHER "羽中仙"
!define PRODUCT_WEB       "http://127.0.0.1:5001"
!define APP_KEY           "CRM"
!define DATA_DIR          "$APPDATA\CRM"

Name "${PRODUCT_NAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\CRM"
InstallDirRegKey HKCU "Software\${APP_KEY}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64

VIProductVersion "1.0.0.0"
VIAddVersionKey /LANG=1033 "ProductName"     "CRM"
VIAddVersionKey /LANG=1033 "ProductVersion"  "${PRODUCT_VERSION}"
VIAddVersionKey /LANG=1033 "CompanyName"     "YuZhongXian"
VIAddVersionKey /LANG=1033 "LegalCopyright"  "Copyright (C) 2026 YuZhongXian"
VIAddVersionKey /LANG=1033 "FileDescription" "CRM Setup"
VIAddVersionKey /LANG=1033 "FileVersion"     "${PRODUCT_VERSION}"
VIAddVersionKey /LANG=2052 "ProductName"     "${PRODUCT_NAME}"
VIAddVersionKey /LANG=2052 "ProductVersion"  "${PRODUCT_VERSION}"
VIAddVersionKey /LANG=2052 "CompanyName"     "${PRODUCT_PUBLISHER}"
VIAddVersionKey /LANG=2052 "LegalCopyright"  "版权所有 (C) 2026 ${PRODUCT_PUBLISHER}"
VIAddVersionKey /LANG=2052 "FileDescription" "${PRODUCT_NAME} 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion"     "${PRODUCT_VERSION}"

!include "MUI2.nsh"
!include "LogicLib.nsh"

!define MUI_ABORTWARNING
!define MUI_ICON   "..\AppIcon.ico"
!define MUI_UNICON "..\AppIcon.ico"
!define MUI_WELCOMEPAGE_TITLE "${PRODUCT_NAME}"
!define MUI_WELCOMEPAGE_TEXT "本程序会把 CRM 安装到你自己的用户目录，不需要管理员权限。$\r$\n$\r$\n安装完成后会自动打开浏览器进入系统；数据保存在 $\"%APPDATA%\CRM$\"，卸载程序不会删除数据。"
!define MUI_FINISHPAGE_RUN $INSTDIR\python\pythonw.exe
!define MUI_FINISHPAGE_RUN_TEXT "立即启动 ${PRODUCT_SHORT}"
!define MUI_FINISHPAGE_RUN_FUNCTION "LaunchCRM"
!define MUI_FINISHPAGE_LINK "使用说明"
!define MUI_FINISHPAGE_LINK_LOCATION "$INSTDIR\使用说明.txt"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "SimpChinese"

Function LaunchCRM
  Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\app\launcher.py"'
FunctionEnd

Section "CRM 程序" SecMain
  SectionIn RO

  ; 先清掉旧版本的程序文件（数据在 %APPDATA%，不受影响）
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"

  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}\*.*"

  ; 图标（快捷方式用）
  SetOutPath "$INSTDIR"
  File "..\AppIcon.ico"

  CreateDirectory "${DATA_DIR}"

  CreateDirectory "$SMPROGRAMS\${PRODUCT_SHORT}"
  CreateShortCut "$SMPROGRAMS\${PRODUCT_SHORT}\${PRODUCT_NAME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\launcher.py"' "$INSTDIR\AppIcon.ico" 0
  CreateShortCut "$DESKTOP\${PRODUCT_NAME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\launcher.py"' "$INSTDIR\AppIcon.ico" 0

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  WriteRegStr HKCU "Software\${APP_KEY}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "Publisher" "${PRODUCT_PUBLISHER}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "DisplayIcon" "$INSTDIR\AppIcon.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "NoRepair" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}" "EstimatedSize" 51200
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\${PRODUCT_NAME}.lnk"
  Delete "$SMPROGRAMS\${PRODUCT_SHORT}\${PRODUCT_NAME}.lnk"
  RMDir "$SMPROGRAMS\${PRODUCT_SHORT}"

  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_KEY}"
  DeleteRegKey HKCU "Software\${APP_KEY}"

  RMDir /r "$INSTDIR"

  ; 数据单独确认：默认保留，避免误删
  IfFileExists "${DATA_DIR}\crm.db" 0 done
    MessageBox MB_YESNO|MB_ICONQUESTION "是否同时删除数据库等全部数据？$\r$\n$\r$\n${DATA_DIR}$\r$\n$\r$\n选择「否」则保留数据，以后重装可直接继续使用。" IDNO done
    RMDir /r "${DATA_DIR}"
  done:
SectionEnd
