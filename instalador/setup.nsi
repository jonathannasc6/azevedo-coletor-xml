; Azevedo Coletor de XML — instalador Windows (NSIS 3, 64 bits)
; Gerar: scripts/montar_instalador.sh <base-python.zip> <saída>
; Silencioso (ex.: por acesso remoto): Setup.exe /S  — lê coletor.ini da mesma pasta do instalador.
; coletor.ini (opcional, também preenche a tela):
;   [coletor]  nome= cnpjs= remetente= senha= destino= aviso= desde=dd/mm/aaaa pastas=C:\pasta1;D:\pasta2
Unicode true
Target amd64-unicode
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"

!ifndef VER
  !define VER "0.0.0"
!endif
!ifndef SRC
  !define SRC ".."
!endif
!define APP "Azevedo Coletor de XML"
!define TAREFA "Azevedo Coletor de XML"
!define UNREG "Software\Microsoft\Windows\CurrentVersion\Uninstall\AzevedoColetorXML"

Name "${APP}"
Caption "${APP} ${VER}"
OutFile "${SRC}\dist\AzevedoColetorXML-Setup-${VER}.exe"
InstallDir "$PROGRAMFILES64\AzevedoColetor"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
ShowInstDetails show
BrandingText "Azevedo Contabilidade - ${VER}"
VIProductVersion "${VER}.0"
VIAddVersionKey /LANG=0 "ProductName" "${APP}"
VIAddVersionKey /LANG=0 "FileVersion" "${VER}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VER}"
VIAddVersionKey /LANG=0 "CompanyName" "Azevedo Contabilidade"
VIAddVersionKey /LANG=0 "FileDescription" "Instalador do ${APP}"
VIAddVersionKey /LANG=0 "LegalCopyright" "Azevedo Contabilidade"

!define MUI_ICON "azevedo.ico"
!define MUI_UNICON "azevedo.ico"
!define MUI_ABORTWARNING

Var Nome
Var Cnpjs
Var Remetente
Var Senha
Var Destino
Var Aviso
Var Desde
Var Pastas
Var hNome
Var hCnpjs
Var hRemetente
Var hSenha
Var hDestino
Var hAviso
Var hDesde
Var hPastas
Var Dados
Var Preparado

!define MUI_WELCOMEPAGE_TITLE "${APP} ${VER}"
!define MUI_WELCOMEPAGE_TEXT "Este programa manda para a Azevedo Contabilidade, sozinho e de hora em hora, os XML das notas de venda (NF-e e NFC-e) que o emissor desta empresa grava neste computador.$\r$\n$\r$\nEle só lê os XML autorizados pela SEFAZ desta empresa, não altera nenhum arquivo e não mexe no emissor.$\r$\n$\r$\nSe já estiver instalado, será atualizado mantendo a configuração."
!insertmacro MUI_PAGE_WELCOME
Page custom PaginaConfig PaginaConfigSair
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "Coletor instalado"
!define MUI_FINISHPAGE_TEXT "Pronto. O coletor já está procurando as pastas do emissor e vai rodar sozinho de hora em hora, mesmo sem ninguém logado.$\r$\n$\r$\nO escritório recebe um e-mail de teste agora e um sinal de vida por dia. Se as notas pararem de chegar, o escritório é avisado.$\r$\n$\r$\nA situação pode ser vista em Iniciar > Azevedo Coletor de XML."
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "PortugueseBR"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Este coletor precisa do Windows de 64 bits." /SD IDOK
    Abort
  ${EndIf}
  SetShellVarContext all
  SetRegView 64
  StrCpy $Dados "$COMMONAPPDATA\AzevedoColetor"
  StrCpy $Preparado "0"
  InitPluginsDir
  ; reinstalação: pega a configuração atual (sem a senha)
  ${If} ${FileExists} "$INSTDIR\iniciar.py"
    nsExec::ExecToStack '"$INSTDIR\python\python.exe" -I "$INSTDIR\iniciar.py" --exportar-config "$PLUGINSDIR\atual.ini"'
    Pop $0
    Pop $1
    Push "$PLUGINSDIR\atual.ini"
    Call LerIni
  ${EndIf}
  ; coletor.ini ao lado do instalador (preparado pelo escritório) completa ou substitui
  ${If} ${FileExists} "$EXEDIR\coletor.ini"
    Push "$EXEDIR\coletor.ini"
    Call LerIni
  ${EndIf}
FunctionEnd

!macro LER_CHAVE VAR CHAVE
  ReadINIStr $0 $R0 "coletor" "${CHAVE}"
  ${If} $0 != ""
    StrCpy ${VAR} $0
  ${EndIf}
!macroend

Function LerIni
  Exch $R0
  !insertmacro LER_CHAVE $Nome "nome"
  !insertmacro LER_CHAVE $Cnpjs "cnpjs"
  !insertmacro LER_CHAVE $Remetente "remetente"
  !insertmacro LER_CHAVE $Senha "senha"
  !insertmacro LER_CHAVE $Destino "destino"
  !insertmacro LER_CHAVE $Aviso "aviso"
  !insertmacro LER_CHAVE $Desde "desde"
  !insertmacro LER_CHAVE $Pastas "pastas"
  Pop $R0
FunctionEnd

!macro CAMPO Y ROTULO HANDLE VALOR
  ${NSD_CreateLabel} 0 ${Y}u 34% 12u "${ROTULO}"
  Pop $0
  ${NSD_CreateText} 35% ${Y}u 65% 12u "${VALOR}"
  Pop ${HANDLE}
!macroend

Function PaginaConfig
  !insertmacro MUI_HEADER_TEXT "Empresa e envio" "Dados da empresa e do e-mail que leva os XML ao escritório."
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  !insertmacro CAMPO 0 "Nome da empresa" $hNome $Nome
  !insertmacro CAMPO 16 "CNPJ (vários: separe por vírgula)" $hCnpjs $Cnpjs
  !insertmacro CAMPO 32 "E-mail remetente (Gmail)" $hRemetente $Remetente
  ${NSD_CreateLabel} 0 48u 34% 12u "Senha de app do remetente"
  Pop $0
  ${NSD_CreatePassword} 35% 48u 65% 12u "$Senha"
  Pop $hSenha
  !insertmacro CAMPO 64 "E-mail que o Captura lê" $hDestino $Destino
  !insertmacro CAMPO 80 "E-mail para avisos" $hAviso $Aviso
  !insertmacro CAMPO 96 "Notas a partir de (dd/mm/aaaa)" $hDesde $Desde
  !insertmacro CAMPO 112 "Pastas extras (opcional; separe por ;)" $hPastas $Pastas
  ${NSD_CreateLabel} 0 128u 100% 12u "Em branco: a senha atual é mantida e as notas começam no 1º dia do mês anterior."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function PaginaConfigSair
  ${NSD_GetText} $hNome $Nome
  ${NSD_GetText} $hCnpjs $Cnpjs
  ${NSD_GetText} $hRemetente $Remetente
  ${NSD_GetText} $hSenha $Senha
  ${NSD_GetText} $hDestino $Destino
  ${NSD_GetText} $hAviso $Aviso
  ${NSD_GetText} $hDesde $Desde
  ${NSD_GetText} $hPastas $Pastas
  Call Preparar
  ${If} $Preparado != "1"
    Abort
  ${EndIf}
FunctionEnd

; Extrai os arquivos, protege a pasta de dados, grava e confere a configuração e manda o e-mail de teste.
; Em caso de erro mostra a mensagem e deixa $Preparado = 0 (a tela continua aberta para corrigir).
Function Preparar
  StrCpy $Preparado "0"
  ${If} $Cnpjs == ""
    MessageBox MB_ICONEXCLAMATION "Informe o CNPJ da empresa." /SD IDOK
    Return
  ${EndIf}
  nsExec::Exec 'schtasks /End /TN "${TAREFA}"'
  Pop $0
  SetOutPath "$INSTDIR"
  File /r /x __pycache__ "${SRC}\python"
  File "${SRC}\instalador\iniciar.py"
  SetOutPath "$INSTDIR\app"
  File /r /x __pycache__ "${SRC}\coletor"
  ; dados só para SYSTEM e Administradores; a pasta da situação também pode ser lida pelos usuários
  CreateDirectory "$Dados\dados"
  CreateDirectory "$Dados\app"
  CreateDirectory "$Dados\situacao"
  nsExec::Exec 'icacls "$Dados" /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F'
  Pop $0
  nsExec::Exec 'icacls "$Dados\situacao" /grant *S-1-5-32-545:(OI)(CI)RX'
  Pop $0
  ; arquivo temporário com o que foi digitado (o coletor lê, cifra a senha e apaga)
  FileOpen $9 "$PLUGINSDIR\cfg.txt" w
  FileWriteUTF16LE /BOM $9 "nome=$Nome$\r$\n"
  FileWriteUTF16LE $9 "cnpjs=$Cnpjs$\r$\n"
  FileWriteUTF16LE $9 "remetente=$Remetente$\r$\n"
  FileWriteUTF16LE $9 "senha=$Senha$\r$\n"
  FileWriteUTF16LE $9 "destino=$Destino$\r$\n"
  FileWriteUTF16LE $9 "aviso=$Aviso$\r$\n"
  FileWriteUTF16LE $9 "desde=$Desde$\r$\n"
  FileWriteUTF16LE $9 "pastas=$Pastas$\r$\n"
  FileClose $9
  StrCpy $Senha ""
  nsExec::ExecToStack '"$INSTDIR\python\python.exe" -I "$INSTDIR\iniciar.py" --configurar "$PLUGINSDIR\cfg.txt"'
  Pop $0
  Pop $1
  Delete "$PLUGINSDIR\cfg.txt"
  ${If} $0 != "0"
    DetailPrint "Configuração: $1"
    MessageBox MB_ICONEXCLAMATION "A configuração não foi aceita:$\r$\n$\r$\n$1" /SD IDOK
    Return
  ${EndIf}
  nsExec::ExecToStack '"$INSTDIR\python\python.exe" -I "$INSTDIR\iniciar.py" --testar-envio'
  Pop $0
  Pop $1
  ${If} $0 != "0"
    DetailPrint "Teste de envio: $1"
    MessageBox MB_ICONEXCLAMATION "Não consegui mandar o e-mail de teste:$\r$\n$\r$\n$1$\r$\n$\r$\nConfira o e-mail remetente e a senha de app (digite a senha de novo)." /SD IDOK
    Return
  ${EndIf}
  DetailPrint "$1"
  StrCpy $Preparado "1"
FunctionEnd

Section "Coletor" SecPrincipal
  SetShellVarContext all
  SetRegView 64
  ${If} ${Silent}
    Call Preparar
    ${If} $Preparado != "1"
      SetErrorLevel 2
      Abort
    ${EndIf}
  ${EndIf}
  nsExec::ExecToStack '"$INSTDIR\python\python.exe" -I "$INSTDIR\iniciar.py" --instalar-tarefa "$INSTDIR"'
  Pop $0
  Pop $1
  ${If} $0 != "0"
    DetailPrint "Tarefa agendada: $1"
    MessageBox MB_ICONSTOP "Não foi possível criar a tarefa agendada:$\r$\n$1" /SD IDOK
    SetErrorLevel 3
    Abort
  ${EndIf}
  WriteUninstaller "$INSTDIR\desinstalar.exe"
  CreateDirectory "$SMPROGRAMS\${APP}"
  CreateShortcut "$SMPROGRAMS\${APP}\Situação do coletor.lnk" "$Dados\situacao\situacao.html"
  WriteRegStr HKLM "${UNREG}" "DisplayName" "${APP}"
  WriteRegStr HKLM "${UNREG}" "DisplayVersion" "${VER}"
  WriteRegStr HKLM "${UNREG}" "Publisher" "Azevedo Contabilidade"
  WriteRegStr HKLM "${UNREG}" "UninstallString" '"$INSTDIR\desinstalar.exe"'
  WriteRegStr HKLM "${UNREG}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKLM "${UNREG}" "NoModify" 1
  WriteRegDWORD HKLM "${UNREG}" "NoRepair" 1
  nsExec::Exec 'schtasks /Run /TN "${TAREFA}"'
  Pop $0
  DetailPrint "Coletor instalado; a primeira rodada já começou."
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  SetRegView 64
  nsExec::Exec 'schtasks /End /TN "${TAREFA}"'
  Pop $0
  nsExec::Exec 'schtasks /Delete /TN "${TAREFA}" /F'
  Pop $0
  RMDir /r "$SMPROGRAMS\${APP}"
  RMDir /r "$INSTDIR"
  RMDir /r "$COMMONAPPDATA\AzevedoColetor"
  DeleteRegKey HKLM "${UNREG}"
SectionEnd
