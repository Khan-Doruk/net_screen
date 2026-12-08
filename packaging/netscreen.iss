; Inno Setup script for NetScreen. Built by packaging\build.ps1 after PyInstaller.
;
; Npcap is not inside this setup: its free licence does not allow redistribution
; (https://npcap.com/#download). When Npcap is missing, setup offers to download
; the official installer from npcap.com and opens it, so the user installs Npcap
; with Npcap's own wizard and licence. Uninstalling NetScreen leaves Npcap alone.

#define AppName "NetScreen"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define NpcapVersion "1.90"
#define NpcapUrl "https://npcap.com/dist/npcap-" + NpcapVersion + ".exe"

[Setup]
AppId={{51471E1B-BCAC-407D-B7B2-6229605DF4E0}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=NetScreen team (NJIT ECE 422)
AppPublisherURL=https://github.com/Khan-Doruk/net_screen
AppSupportURL=https://github.com/Khan-Doruk/net_screen
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; installs for the current user without admin rights; Npcap's own installer asks for them
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=NetScreen-Setup-{#AppVersion}
SetupIconFile=netscreen.ico
UninstallDisplayIcon={app}\NetScreen.exe
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "npcap"; Description: "Download and install Npcap {#NpcapVersion} from npcap.com (needed for live capture; its own installer opens)"; Check: NeedNpcap
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\NetScreen\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef WithDemos
; demo recordings for the Demo tab (build.ps1 -WithDemos)
Source: "..\data\raw\*.pcapng"; DestDir: "{app}\data\raw"; Flags: ignoreversion
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\NetScreen.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\NetScreen.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NetScreen.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  DownloadPage: TDownloadWizardPage;

function NpcapInstalled: Boolean;
begin
  // the same file app\pcap.py loads; {sys} is the 64-bit System32 in 64-bit install mode
  Result := FileExists(ExpandConstant('{sys}\Npcap\wpcap.dll'));
end;

function NeedNpcap: Boolean;
begin
  Result := not NpcapInstalled;
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), SetupMessage(msgPreparingDesc), nil);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and WizardIsTaskSelected('npcap') then
  begin
    DownloadPage.Clear;
    DownloadPage.Add('{#NpcapUrl}', 'npcap-setup.exe', '');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
      except
        if DownloadPage.AbortedByUser then
          Log('Npcap download cancelled.')
        else
          SuppressibleMsgBox('Npcap could not be downloaded: ' + AddPeriod(GetExceptionMessage) + #13#10#13#10 +
            'NetScreen will still be installed and the Demo works. For live capture, install Npcap from https://npcap.com and start NetScreen again.',
            mbError, MB_OK, IDOK);
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Installer: String;
  ResultCode: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  Installer := ExpandConstant('{tmp}\npcap-setup.exe');
  if not (WizardIsTaskSelected('npcap') and FileExists(Installer)) then
    exit;
  WizardForm.StatusLabel.Caption := 'Waiting for the Npcap installer to finish...';
  // ShellExec, not Exec: the Npcap installer needs admin rights and Windows asks for them
  if not ShellExec('', Installer, '', '', SW_SHOW, ewWaitUntilTerminated, ResultCode) then
    Log('Npcap installer did not start: ' + SysErrorMessage(ResultCode));
  if not NpcapInstalled then
    SuppressibleMsgBox('Npcap is not installed, so live capture will not work yet. The Demo works without it. ' +
      'You can install Npcap later from https://npcap.com and start NetScreen again.', mbInformation, MB_OK, IDOK);
end;
