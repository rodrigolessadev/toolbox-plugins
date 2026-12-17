#ifndef AppVersion
  #define AppVersion "1.7.0"
#endif

[Setup]
AppId={{8D6B4A2E-1B93-4F55-9D71-3F5D149E288A}
AppName=Logon AWS & Port Forwarding
AppVersion={#AppVersion}
AppVerName=Logon AWS & Port Forwarding {#AppVersion}
AppPublisher=Toolbox
DefaultDirName={localappdata}\LogonAWS
DefaultGroupName=Logon AWS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=LogonAWS-Setup-{#AppVersion}
SetupIconFile=..\ui\assets\cloud-cog.ico
UninstallDisplayIcon={app}\LogonAWS.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
AppMutex=LogonAWSStandaloneMutex
CloseApplications=yes
RestartApplications=yes
CloseApplicationsFilter=*.exe

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar ícone na Área de Trabalho"; GroupDescription: "Atalhos adicionais:"; Flags: unchecked

[Files]
Source: "dist\LogonAWS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Logon AWS & Port Forwarding"; Filename: "{app}\LogonAWS.exe"
Name: "{group}\Desinstalar Logon AWS"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Logon AWS & Port Forwarding"; Filename: "{app}\LogonAWS.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LogonAWS.exe"; Description: "Iniciar Logon AWS & Port Forwarding"; Flags: nowait postinstall skipifsilent
