; Installeur Windows de Private Browser (version Qt WebEngine), sans droits administrateur.
; makensis /DVERSION=0.4.0 /DSRC=dist\PrivateBrowser /DOUT=dist\private-browser_0.4.0-windows-setup.exe installer-qt.nsi
Unicode true
!define APPNAME "Private Browser"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PrivateBrowser"

Name "${APPNAME} ${VERSION}"
Icon "${SRC}\_internal\ui_linux\icons\private-browser.ico"
UninstallIcon "${SRC}\_internal\ui_linux\icons\private-browser.ico"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\PrivateBrowser"
RequestExecutionLevel user
SetCompressor /SOLID lzma

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "Install"
  SetOutPath "$INSTDIR"
  File /r "${SRC}\*"
  CreateDirectory "$SMPROGRAMS\Private Browser"
  CreateShortCut "$SMPROGRAMS\Private Browser\Private Browser.lnk" "$INSTDIR\PrivateBrowser.exe"
  CreateShortCut "$DESKTOP\Private Browser.lnk" "$INSTDIR\PrivateBrowser.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "ProAppli"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\PrivateBrowser.exe"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  ; Les profils, clés et réglages (%APPDATA%\PrivateBrowser) sont conservés.
  Delete "$DESKTOP\Private Browser.lnk"
  RMDir /r "$SMPROGRAMS\Private Browser"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${REGKEY}"
SectionEnd
