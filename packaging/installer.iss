; Inno Setup 6 — tạo bộ cài Setup .exe từ thư mục dist\JapaneseDictionary (chạy build_windows.bat trước).
; Cài vào %LOCALAPPDATA%\Programs (không cần quyền admin); dữ liệu người dùng nằm riêng ở %LOCALAPPDATA%\JapaneseDictionaryPDK
; nên gỡ / cập nhật app không mất dữ liệu.
#define AppName "Japanese Dictionary PDK"
#ifndef AppVersion
  #define AppVersion "3.94"
#endif
#define AppExe "JapaneseDictionary.exe"

[Setup]
AppId={{8C5E3B1A-5D8E-4B0B-9A52-0A1B2C3D4E92}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=PDK
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=JapaneseDictionary-Setup-{#AppVersion}
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng ngoài màn hình Desktop"; GroupDescription: "Biểu tượng:"

[Files]
Source: "..\dist\JapaneseDictionary\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Mở {#AppName}"; Flags: nowait postinstall skipifsilent
