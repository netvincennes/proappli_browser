; Installeur Windows de Private Browser (version Qt WebEngine), sans droits administrateur.
; makensis /DVERSION=0.4.0 /DSRC=dist\PrivateBrowser /DOUT=dist\private-browser_0.4.0-windows-setup.exe installer-qt.nsi
Unicode true
!include "FileFunc.nsh"
!define APPNAME "Private Browser"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PrivateBrowser"
; Déclaration comme navigateur (registre de l'utilisateur) : Windows le propose alors dans
; Paramètres > Applications par défaut. Le choix final reste à l'utilisateur.
!define CLIENTKEY "Software\Clients\StartMenuInternet\PrivateBrowser"
!define PROGID_URL "PrivateBrowserURL"
!define PROGID_HTML "PrivateBrowserHTML"
!define PROGID_PDF "PrivateBrowserPDF"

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
  Call RegisterBrowser
SectionEnd

Function RegisterBrowser
  ; Types : liens web (URL) et pages HTML. « -- » : le lien ne peut pas être pris pour une option.
  WriteRegStr HKCU "Software\Classes\${PROGID_URL}" "" "Lien web (Private Browser)"
  WriteRegStr HKCU "Software\Classes\${PROGID_URL}" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\${PROGID_URL}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr HKCU "Software\Classes\${PROGID_URL}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  WriteRegStr HKCU "Software\Classes\${PROGID_HTML}" "" "Page web (Private Browser)"
  WriteRegStr HKCU "Software\Classes\${PROGID_HTML}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr HKCU "Software\Classes\${PROGID_HTML}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  WriteRegStr HKCU "Software\Classes\${PROGID_PDF}" "" "Document PDF (Private Browser)"
  WriteRegStr HKCU "Software\Classes\${PROGID_PDF}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr HKCU "Software\Classes\${PROGID_PDF}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  ; « Ouvrir avec » propose Private Browser pour ces fichiers, sans changer le choix actuel.
  WriteRegStr HKCU "Software\Classes\.pdf\OpenWithProgids" "${PROGID_PDF}" ""
  WriteRegStr HKCU "Software\Classes\.html\OpenWithProgids" "${PROGID_HTML}" ""
  WriteRegStr HKCU "Software\Classes\.htm\OpenWithProgids" "${PROGID_HTML}" ""
  WriteRegStr HKCU "Software\Classes\.xhtml\OpenWithProgids" "${PROGID_HTML}" ""
  ; Le navigateur et ses capacités.
  WriteRegStr HKCU "${CLIENTKEY}" "" "${APPNAME}"
  WriteRegStr HKCU "${CLIENTKEY}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr HKCU "${CLIENTKEY}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe"'
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities" "ApplicationName" "${APPNAME}"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities" "ApplicationDescription" "Navigateur web libre orienté vie privée"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities" "ApplicationIcon" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\StartMenu" "StartMenuInternet" "PrivateBrowser"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\URLAssociations" "http" "${PROGID_URL}"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\URLAssociations" "https" "${PROGID_URL}"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\FileAssociations" ".html" "${PROGID_HTML}"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\FileAssociations" ".htm" "${PROGID_HTML}"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\FileAssociations" ".xhtml" "${PROGID_HTML}"
  WriteRegStr HKCU "${CLIENTKEY}\Capabilities\FileAssociations" ".pdf" "${PROGID_PDF}"
  WriteRegStr HKCU "Software\RegisteredApplications" "${APPNAME}" "${CLIENTKEY}\Capabilities"
  ; Prévenir l'Explorateur que les associations ont changé.
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
FunctionEnd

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
  ; Déclaration comme navigateur (le choix par défaut de Windows revient alors au navigateur précédent).
  DeleteRegValue HKCU "Software\RegisteredApplications" "${APPNAME}"
  DeleteRegKey HKCU "${CLIENTKEY}"
  DeleteRegValue HKCU "Software\Classes\.html\OpenWithProgids" "${PROGID_HTML}"
  DeleteRegValue HKCU "Software\Classes\.htm\OpenWithProgids" "${PROGID_HTML}"
  DeleteRegValue HKCU "Software\Classes\.xhtml\OpenWithProgids" "${PROGID_HTML}"
  DeleteRegValue HKCU "Software\Classes\.pdf\OpenWithProgids" "${PROGID_PDF}"
  DeleteRegKey HKCU "Software\Classes\${PROGID_PDF}"
  DeleteRegKey HKCU "Software\Classes\${PROGID_URL}"
  DeleteRegKey HKCU "Software\Classes\${PROGID_HTML}"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd
