; ActivityTracker インストーラー (Inno Setup 6)
; ローカルビルド: build_installer.bat / CI: .github/workflows/release.yml
; バージョンは ISCC の /DMyAppVersion=... で上書き可能(未指定なら下記既定)。

#ifndef MyAppVersion
  #define MyAppVersion "0.1.1"
#endif
#define MyAppName "ActivityTracker"
#define MyAppPublisher "PointLights for entertainment"
#define MyAppURL "https://github.com/PointLights-AkiraShimazoe/ActivityTracker"
#define MyAppExeName "ActivityTracker.exe"

[Setup]
; AppId は一意の GUID(更新時も固定する)
AppId={{8E2B7C4A-1F3D-4E6A-9B0C-7A1E2D3F4B5C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=ActivityTracker-Setup-{#MyAppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 管理者権限なしでユーザー領域へインストール(社内配布向け)
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "デスクトップにショートカットを作成する"; GroupDescription: "追加のショートカット:"; Flags: unchecked
Name: "startupicon"; Description: "Windows のログオン時に自動的に起動する"; GroupDescription: "自動起動:"; Flags: unchecked

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{#MyAppName} をアンインストール"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startupicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{#MyAppName} を起動する"; Flags: nowait postinstall skipifsilent
