; Installeur Windows de Private Browser (version Qt WebEngine), sans droits administrateur.
; makensis /DVERSION=0.4.0 /DSRC=dist\PrivateBrowser /DOUT=dist\private-browser_0.4.0-windows-setup.exe installer-qt.nsi
Unicode true
!include "FileFunc.nsh"
!define APPNAME "Private Browser"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PrivateBrowser"

Name "${APPNAME} ${VERSION}"
Icon "${SRC}\_internal\ui_linux\icons\private-browser.ico"
UninstallIcon "${SRC}\_internal\ui_linux\icons\private-browser.ico"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\PrivateBrowser"
; Mise à jour : même dossier que l'installation précédente.
InstallDirRegKey HKCU "${REGKEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "Install"
  ; Mise à jour lancée par le navigateur : attendre qu'il soit fermé (exe verrouillé), 30 s au plus.
  StrCpy $0 0
  wait_loop:
    IfFileExists "$INSTDIR\PrivateBrowser.exe" 0 wait_done
    ClearErrors
    FileOpen $1 "$INSTDIR\PrivateBrowser.exe" a
    IfErrors 0 wait_open
    IntOp $0 $0 + 1
    IntCmp $0 60 wait_fail
    Sleep 500
    Goto wait_loop
  wait_open:
    FileClose $1
    Goto wait_done
  wait_fail:
    MessageBox MB_ICONSTOP "Private Browser est encore ouvert : fermez-le puis relancez l'installation." /SD IDOK
    Abort
  wait_done:
  ; Anciens fichiers de l'application (pas les données de l'utilisateur, rangées dans %APPDATA%).
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "${SRC}\*"
  CreateDirectory "$SMPROGRAMS\Private Browser"
  CreateShortCut "$SMPROGRAMS\Private Browser\Private Browser.lnk" "$INSTDIR\PrivateBrowser.exe"
  CreateShortCut "$DESKTOP\Private Browser.lnk" "$INSTDIR\PrivateBrowser.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "ProAppli"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\PrivateBrowser.exe"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
SectionEnd

Function .onInstSuccess
  ; /RELAUNCH : mise à jour depuis le navigateur, qui est relancé à la fin.
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/RELAUNCH" $1
  IfErrors +2 0
    Exec '"$INSTDIR\PrivateBrowser.exe"'
FunctionEnd

Section "Uninstall"
  ; Les profils, clés et réglages (%APPDATA%\PrivateBrowser) sont conservés.
  Delete "$DESKTOP\Private Browser.lnk"
  RMDir /r "$SMPROGRAMS\Private Browser"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${REGKEY}"
SectionEnd
