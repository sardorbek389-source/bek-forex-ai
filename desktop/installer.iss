#define MyAppName "BEK FOREX AI"
#define MyAppVersion "0.2.1"
#define MyAppPublisher "BEK FOREX AI"
#define MyAppExeName "BEK FOREX AI.exe"

[Setup]
AppId={{A4F7B9C2-0D13-4E98-8B4A-5F7D2A9C6101}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\BEK FOREX AI
DefaultGroupName={#MyAppName}
OutputDir=..\dist-installer
OutputBaseFilename=BEK-FOREX-AI-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64
UninstallDisplayIcon={app}\{#MyAppExeName}

[Files]
Source: "..\dist\BEK FOREX AI\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\mt5\BEK_FOREX_AI_Overlay.mq5"; DestDir: "{app}\MT5 Integration"; Flags: ignoreversion
Source: "..\mt5\README.md"; DestDir: "{app}\MT5 Integration"; DestName: "README.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\BEK FOREX AI"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\BEK FOREX AI"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\BEK FOREX AI"; Filename: "{app}\{#MyAppExeName}"; Tasks: startupapp

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"
Name: "startupapp"; Description: "Start BEK FOREX AI automatically when Windows starts"; GroupDescription: "Automatic startup:" 

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch BEK FOREX AI"; Flags: postinstall nowait skipifsilent
