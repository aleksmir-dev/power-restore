; Inno Setup script для Power On After Power Loss (Qt/PySide6-сборка).
;
; Собирает установщик из готовой сборки PyInstaller (dist\power-restore).
; Запуск:
;   ISCC /DAppVersion=1.1.0 /DSourceDir="..\dist\power-restore" installer\installer.iss
;
; Результат: dist\PowerRestore-Setup-<версия>.exe

#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif

#ifndef SourceDir
  #define SourceDir "..\dist\power-restore"
#endif

#define AppName "Power On After Power Loss"
#define AppPublisher "Aleks"
#define AppExeName "power-restore.exe"

[Setup]
; Уникальный идентификатор приложения; НЕ менять между версиями
AppId={{7E2B9D4C-1A6F-4C3E-8B5D-2F9A0C7E4D38}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputBaseFilename=PowerRestore-Setup-{#AppVersion}
OutputDir=..\dist
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#AppExeName}
SetupIconFile=..\assets\icon.ico
; Мин. ОС — Windows Server 2016 / Windows 10 (build 14393+)
MinVersion=10.0.14393

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
