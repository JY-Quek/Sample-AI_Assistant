; Inno Setup Script for AI Assistant
; Creates Windows installer with Ollama dependency handling

#define AppName "AI Assistant"
#define AppVersion "1.0.0"
#define AppPublisher "AI Assistant"
#define AppURL "https://github.com/aiassistant"
#define AppExeName "AIAssistant.exe"

[Setup]
; Basic app info
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}

; Install location
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes

; Output settings
OutputDir=..\dist\installer
OutputBaseFilename=AIAssistant_Setup_{#AppVersion}
SetupIconFile=..\assets\icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes

; Windows settings
MinVersion=10.0
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64

; Appearance
WizardStyle=modern
WizardImageFile=..\assets\wizard_image.bmp
WizardSmallImageFile=..\assets\wizard_small.bmp

; Uninstall
UninstallDisplayIcon={app}\{#AppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce
Name: "startupicon"; Description: "Start with Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
; Main application files from PyInstaller output
Source: "..\dist\AIAssistant\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Ollama installer (downloaded during install if needed)
; We download it dynamically rather than bundling it

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
; Add to Windows startup if selected
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExeName}"""; Flags: uninsdeletevalue; Tasks: startupicon

[Run]
; Run the app after installation
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  OllamaDownloadPage: TDownloadWizardPage;
  NeedsOllamaInstall: Boolean;

// Check if Ollama is installed
function IsOllamaInstalled: Boolean;
var
  OllamaPath1, OllamaPath2: String;
begin
  // Check common installation paths
  OllamaPath1 := ExpandConstant('{localappdata}\Programs\Ollama\ollama.exe');
  OllamaPath2 := ExpandConstant('{pf}\Ollama\ollama.exe');
  
  Result := FileExists(OllamaPath1) or FileExists(OllamaPath2);
  
  // Also check PATH
  if not Result then
  begin
    if RegQueryStringValue(HKLM, 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment', 'Path', OllamaPath1) then
    begin
      if Pos('ollama', LowerCase(OllamaPath1)) > 0 then
        Result := True;
    end;
  end;
end;

// Check if Ollama is in PATH
function OllamaInPath: Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec('cmd.exe', '/c ollama --version', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := Result and (ResultCode = 0);
end;

procedure InitializeWizard;
begin
  // Check Ollama status
  NeedsOllamaInstall := not IsOllamaInstalled and not OllamaInPath;
  
  // Create download page for Ollama
  OllamaDownloadPage := CreateDownloadPage(
    'Installing Dependencies',
    'Please wait while Ollama is being downloaded...',
    nil
  );
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  OllamaInstallerPath: String;
  ResultCode: Integer;
begin
  Result := True;
  
  // After ready page, install Ollama if needed
  if (CurPageID = wpReady) and NeedsOllamaInstall then
  begin
    OllamaDownloadPage.Clear;
    OllamaDownloadPage.Add(
      'https://ollama.com/download/OllamaSetup.exe',
      'OllamaSetup.exe',
      ''
    );
    OllamaDownloadPage.Show;
    
    try
      OllamaDownloadPage.Download;
      OllamaInstallerPath := ExpandConstant('{tmp}\OllamaSetup.exe');
      
      // Run Ollama installer silently
      if FileExists(OllamaInstallerPath) then
      begin
        WizardForm.StatusLabel.Caption := 'Installing Ollama...';
        
        // Run installer with /S for silent mode
        if not Exec(OllamaInstallerPath, '/S', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
        begin
          MsgBox('Failed to run Ollama installer. You may need to install it manually from https://ollama.com', mbError, MB_OK);
        end
        else if ResultCode <> 0 then
        begin
          MsgBox('Ollama installation may have encountered an issue. Please verify the installation.', mbInformation, MB_OK);
        end;
      end;
    except
      MsgBox('Failed to download Ollama. Please install it manually from https://ollama.com', mbError, MB_OK);
    end;
    
    OllamaDownloadPage.Hide;
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    // Post-installation tasks can go here
  end;
end;

// Clean up on uninstall
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // Remove app data folder
    DelTree(ExpandConstant('{localappdata}\AIAssistant'), True, True, True);
  end;
end;

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\AIAssistant"
