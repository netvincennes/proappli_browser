; Installeur Windows de Private Browser (version Qt WebEngine).
; « Pour moi seulement » (conseillé, sans droits administrateur) ou « Pour tous les utilisateurs » (Program Files).
; makensis /DVERSION=0.4.0 /DSRC=dist\PrivateBrowser /DOUT=dist\private-browser_0.4.0-windows-setup.exe installer-qt.nsi
Unicode true
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "nsDialogs.nsh"
!define APPNAME "Private Browser"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PrivateBrowser"
; Déclaration comme navigateur (registre de l'utilisateur) : Windows le propose alors dans
; Paramètres > Applications par défaut. Le choix final reste à l'utilisateur.
!define CLIENTKEY "Software\Clients\StartMenuInternet\PrivateBrowser"
!define PROGID_URL "PrivateBrowserURL"
!define PROGID_HTML "PrivateBrowserHTML"
!define PROGID_PDF "PrivateBrowserPDF"
!define PROGID_EPUB "PrivateBrowserEPUB"

Name "${APPNAME} ${VERSION}"
Icon "${SRC}\_internal\ui_linux\icons\private-browser.ico"
UninstallIcon "${SRC}\_internal\ui_linux\icons\private-browser.ico"
OutFile "${OUT}"
; Dossier : fixé dans .onInit (installation précédente, sinon selon le choix « moi » ou « tous »).
InstallDir ""
Var ForAll        ; 1 : pour tous les utilisateurs
Var RadioMe
Var RadioAll
Var AskedDir      ; dossier imposé par l'option /D=
Var OldUserDir    ; installation « pour moi » remplacée par une installation « pour tous »
RequestExecutionLevel user
SetCompressor /SOLID lzma

Page custom ChoicePage ChoiceLeave
Page directory "" "" DirLeave
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Function .onInit
  SetRegView 64
  StrCpy $ForAll 0
  StrCpy $AskedDir $INSTDIR
  ReadRegStr $1 HKCU "${REGKEY}" "InstallLocation"
  ReadRegStr $2 HKLM "${REGKEY}" "InstallLocation"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/ALLUSERS" $3
  ${IfNot} ${Errors}
    StrCpy $ForAll 1
  ${ElseIf} $1 == ""
  ${AndIf} $2 != ""
    StrCpy $ForAll 1          ; mise à jour d'une installation « pour tous »
  ${EndIf}
  ${If} $ForAll == 1
    UserInfo::GetAccountType
    Pop $4
    ${If} $4 != "Admin"
      ClearErrors
      ${GetOptions} $0 "/ELEVATED" $3
      ${IfNot} ${Errors}
        MessageBox MB_ICONSTOP "Les droits administrateur sont nécessaires pour installer pour tous les utilisateurs." /SD IDOK
        Abort
      ${EndIf}
      Call Elevate
      Quit
    ${EndIf}
  ${EndIf}
  Call ApplyMode
FunctionEnd

; Relance l'installeur avec les droits administrateur (Windows demande l'accord), mêmes options. $0 : options reçues.
Function Elevate
  ClearErrors
  ${If} ${Silent}
    ExecShell "runas" "$EXEPATH" "$0 /S /ALLUSERS /ELEVATED"
  ${Else}
    ExecShell "runas" "$EXEPATH" "$0 /ALLUSERS /ELEVATED"
  ${EndIf}
FunctionEnd

Function ApplyMode
  ${If} $ForAll == 1
    SetShellVarContext all
    StrCpy $INSTDIR "$PROGRAMFILES64\PrivateBrowser"
  ${Else}
    SetShellVarContext current
    StrCpy $INSTDIR "$LOCALAPPDATA\Programs\PrivateBrowser"
  ${EndIf}
  ReadRegStr $1 SHCTX "${REGKEY}" "InstallLocation"
  ${If} $1 != ""
    StrCpy $INSTDIR $1
  ${EndIf}
  ${If} $AskedDir != ""
    StrCpy $INSTDIR $AskedDir
  ${EndIf}
FunctionEnd

Function ChoicePage
  ${If} $ForAll == 1
    Abort                     ; déjà choisi avant la demande de droits
  ${EndIf}
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 24u "Installer Private Browser pour qui ? Vos livres, liens et projets sont rangés à part : ce choix ne les concerne pas."
  Pop $0
  ${NSD_CreateRadioButton} 0 36u 100% 14u "&Pour moi seulement (conseillé)"
  Pop $RadioMe
  ${NSD_CreateRadioButton} 0 56u 100% 14u "Pour &tous les utilisateurs de cet ordinateur (Program Files, droits administrateur)"
  Pop $RadioAll
  ${NSD_Check} $RadioMe
  ${NSD_SetFocus} $RadioMe
  nsDialogs::Show
FunctionEnd

Function ChoiceLeave
  ${NSD_GetState} $RadioAll $0
  ${If} $0 == ${BST_CHECKED}
    ReadRegStr $OldUserDir HKCU "${REGKEY}" "InstallLocation"
    ${GetParameters} $0
    Call Elevate
    ${If} ${Errors}
      Abort                   ; accord refusé : rester sur le choix
    ${EndIf}
    ${If} $OldUserDir != ""   ; un seul programme installé ; réglages et fichiers sont gardés
      ExecWait '"$OldUserDir\Uninstall.exe" /S _?=$OldUserDir'
    ${EndIf}
    Quit
  ${EndIf}
FunctionEnd

Function DirLeave
  ; Le programme a toujours son propre dossier : la désinstallation efface ce dossier entier.
  ${GetFileName} "$INSTDIR" $0
  ${If} $0 != "PrivateBrowser"
    StrCpy $INSTDIR "$INSTDIR\PrivateBrowser"
  ${EndIf}
FunctionEnd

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
  WriteRegStr SHCTX "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr SHCTX "${REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr SHCTX "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr SHCTX "${REGKEY}" "Publisher" "ProAppli"
  WriteRegStr SHCTX "${REGKEY}" "DisplayIcon" "$INSTDIR\PrivateBrowser.exe"
  WriteRegStr SHCTX "${REGKEY}" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegDWORD SHCTX "${REGKEY}" "NoModify" 1
  WriteRegDWORD SHCTX "${REGKEY}" "NoRepair" 1
  Call RegisterBrowser
SectionEnd

Function RegisterBrowser
  ; Types : liens web (URL) et pages HTML. « -- » : le lien ne peut pas être pris pour une option.
  WriteRegStr SHCTX "Software\Classes\${PROGID_URL}" "" "Lien web (Private Browser)"
  WriteRegStr SHCTX "Software\Classes\${PROGID_URL}" "URL Protocol" ""
  WriteRegStr SHCTX "Software\Classes\${PROGID_URL}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr SHCTX "Software\Classes\${PROGID_URL}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  WriteRegStr SHCTX "Software\Classes\${PROGID_HTML}" "" "Page web (Private Browser)"
  WriteRegStr SHCTX "Software\Classes\${PROGID_HTML}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr SHCTX "Software\Classes\${PROGID_HTML}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  WriteRegStr SHCTX "Software\Classes\${PROGID_PDF}" "" "Document PDF (Private Browser)"
  WriteRegStr SHCTX "Software\Classes\${PROGID_EPUB}" "" "Livre EPUB (Private Browser)"
  WriteRegStr SHCTX "Software\Classes\${PROGID_PDF}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr SHCTX "Software\Classes\${PROGID_EPUB}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr SHCTX "Software\Classes\${PROGID_PDF}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  WriteRegStr SHCTX "Software\Classes\${PROGID_EPUB}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe" -- "%1"'
  ; « Ouvrir avec » propose Private Browser pour ces fichiers, sans changer le choix actuel.
  WriteRegStr SHCTX "Software\Classes\.pdf\OpenWithProgids" "${PROGID_PDF}" ""
  WriteRegStr SHCTX "Software\Classes\.epub\OpenWithProgids" "${PROGID_EPUB}" ""
  WriteRegStr SHCTX "Software\Classes\.epubx\OpenWithProgids" "${PROGID_EPUB}" ""
  WriteRegStr SHCTX "Software\Classes\.html\OpenWithProgids" "${PROGID_HTML}" ""
  WriteRegStr SHCTX "Software\Classes\.htm\OpenWithProgids" "${PROGID_HTML}" ""
  WriteRegStr SHCTX "Software\Classes\.xhtml\OpenWithProgids" "${PROGID_HTML}" ""
  ; Le navigateur et ses capacités.
  WriteRegStr SHCTX "${CLIENTKEY}" "" "${APPNAME}"
  WriteRegStr SHCTX "${CLIENTKEY}\DefaultIcon" "" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr SHCTX "${CLIENTKEY}\shell\open\command" "" '"$INSTDIR\PrivateBrowser.exe"'
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities" "ApplicationName" "${APPNAME}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities" "ApplicationDescription" "Navigateur web libre orienté vie privée"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities" "ApplicationIcon" "$INSTDIR\PrivateBrowser.exe,0"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\StartMenu" "StartMenuInternet" "PrivateBrowser"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\URLAssociations" "http" "${PROGID_URL}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\URLAssociations" "https" "${PROGID_URL}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\FileAssociations" ".html" "${PROGID_HTML}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\FileAssociations" ".htm" "${PROGID_HTML}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\FileAssociations" ".xhtml" "${PROGID_HTML}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\FileAssociations" ".pdf" "${PROGID_PDF}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\FileAssociations" ".epub" "${PROGID_EPUB}"
  WriteRegStr SHCTX "${CLIENTKEY}\Capabilities\FileAssociations" ".epubx" "${PROGID_EPUB}"
  WriteRegStr SHCTX "Software\RegisteredApplications" "${APPNAME}" "${CLIENTKEY}\Capabilities"
  ; Prévenir l'Explorateur que les associations ont changé.
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
FunctionEnd

Function .onInstSuccess
  ; /RELAUNCH : mise à jour depuis le navigateur, qui est relancé à la fin.
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/RELAUNCH" $1
  IfErrors +2 0
    Goto relaunch
  Return
  relaunch:
  ${If} $ForAll == 1          ; par l'Explorateur : le navigateur ne doit pas garder les droits administrateur
    Exec '"$WINDIR\explorer.exe" "$INSTDIR\PrivateBrowser.exe"'
  ${Else}
    Exec '"$INSTDIR\PrivateBrowser.exe"'
  ${EndIf}
FunctionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext current
  ReadRegStr $1 HKLM "${REGKEY}" "InstallLocation"
  ${If} $1 != ""
  ${AndIf} $1 == $INSTDIR
    UserInfo::GetAccountType
    Pop $4
    ${If} $4 != "Admin"
      ${If} ${Silent}
        ExecShell "runas" "$INSTDIR\Uninstall.exe" "/S"
      ${Else}
        ExecShell "runas" "$INSTDIR\Uninstall.exe"
      ${EndIf}
      Quit
    ${EndIf}
    SetShellVarContext all
  ${EndIf}
FunctionEnd

Section "Uninstall"
  ; Les profils, clés et réglages (%APPDATA%\PrivateBrowser) et le dossier « proappli » sont conservés.
  Delete "$DESKTOP\Private Browser.lnk"
  RMDir /r "$SMPROGRAMS\Private Browser"
  RMDir /r "$INSTDIR"
  DeleteRegKey SHCTX "${REGKEY}"
  ; Déclaration comme navigateur (le choix par défaut de Windows revient alors au navigateur précédent).
  DeleteRegValue SHCTX "Software\RegisteredApplications" "${APPNAME}"
  DeleteRegKey SHCTX "${CLIENTKEY}"
  DeleteRegValue SHCTX "Software\Classes\.html\OpenWithProgids" "${PROGID_HTML}"
  DeleteRegValue SHCTX "Software\Classes\.htm\OpenWithProgids" "${PROGID_HTML}"
  DeleteRegValue SHCTX "Software\Classes\.xhtml\OpenWithProgids" "${PROGID_HTML}"
  DeleteRegValue SHCTX "Software\Classes\.pdf\OpenWithProgids" "${PROGID_PDF}"
  DeleteRegValue SHCTX "Software\Classes\.epub\OpenWithProgids" "${PROGID_EPUB}"
  DeleteRegValue SHCTX "Software\Classes\.epubx\OpenWithProgids" "${PROGID_EPUB}"
  DeleteRegKey SHCTX "Software\Classes\${PROGID_PDF}"
  DeleteRegKey SHCTX "Software\Classes\${PROGID_EPUB}"
  DeleteRegKey SHCTX "Software\Classes\${PROGID_URL}"
  DeleteRegKey SHCTX "Software\Classes\${PROGID_HTML}"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd
