; ==============================================================================
; U.L.T.R.O.N. Desktop - Script de Instalação Oficial (Inno Setup)
; Arquitetura: x64 | Instalação por usuário (%LOCALAPPDATA%\Programs\ULTRON)
; Fonte canônica única: build\stage\app\*
; ==============================================================================

#ifndef MyAppVersion
  #define MyAppVersion "3.5.0"
#endif
#define MyAppName "U.L.T.R.O.N. Desktop"
#define MyAppPublisher "ULTRON"
#define MyAppExeName "ULTRON.exe"
#define MyAppIcon "..\electron\assets\ULTRON.ico"

[Setup]
AppId={{E68F55A8-2BC4-4C7D-8941-2E92543B660B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/viniciusnpaula-bit/U.L.T.R.O.N.-Desktop
AppSupportURL=https://github.com/viniciusnpaula-bit/U.L.T.R.O.N.-Desktop/issues
AppUpdatesURL=https://github.com/viniciusnpaula-bit/U.L.T.R.O.N.-Desktop/releases
AppComments="Assistente Pessoal Inteligente Autônomo com Núcleo Python e Interface Electron"
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Instalador Oficial do U.L.T.R.O.N. Desktop
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCopyright=Copyright (C) 2026 ULTRON

; Instalação por usuário (zero elevação UAC)
DefaultDirName={localappdata}\Programs\ULTRON
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=force
RestartApplications=yes

; Saída canônica
OutputDir=..\build\dist
OutputBaseFilename=ULTRON-Desktop-v{#MyAppVersion}-win-x64-Setup
SetupIconFile={#MyAppIcon}
UninstallDisplayIcon={app}\electron\assets\ULTRON.ico

Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Payload canônico único gerado por tools/build_setup.py em build\stage\app\
Source: "..\build\stage\app\*"; Excludes: ".portable,permissoes.json"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Políticas de permissão personalizadas do usuário preservadas entre upgrades
Source: "..\build\stage\app\permissoes.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall

; Template .env opcional preservado entre upgrades e desinstalações
Source: "..\.env.example"; DestDir: "{userappdata}\ULTRON"; DestName: ".env"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\electron\assets\ULTRON.ico"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\electron\assets\ULTRON.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
