; Per-user Hebrew installer for DEUS. Compiled by build.ps1:
;   ISCC /DAppVersion=1.3.0 installer\deus.iss
; The file must stay UTF-8 with a BOM, or the Hebrew text breaks.

#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
#ifndef Source
  #define Source "..\dist\DEUS.exe"
#endif
; Matches the mutex in src/main.py.
#ifndef Mutex
  #define Mutex "Local\DEUS-Agent-Instance"
#endif

[Setup]
; Never change AppId: Windows uses it to recognise an existing installation.
AppId={{0B0E1E63-7F0C-4C39-9B53-3C1D7C3D5A41}
AppName=דאוס
AppVersion={#AppVersion}
AppVerName=דאוס {#AppVersion}
AppPublisher=dor2500
AppPublisherURL=https://dor2500.github.io/deus-agent/
AppSupportURL=https://github.com/dor2500/deus-agent/issues
VersionInfoVersion={#AppVersion}
VersionInfoDescription=DEUS Setup
DefaultDirName={localappdata}\Programs\DEUS
DisableDirPage=auto
DisableProgramGroupPage=yes
DisableWelcomePage=no
; Made by scripts/make_terms.py. A silent update skips the page, and DEUS itself asks when the text is new.
LicenseFile=..\assets\terms.txt
PrivilegesRequired=lowest
; The guard is inherited by the copy of DEUS started on the last page. There it
; blocks symbolic links, which the Hugging Face cache uses, so an existing speech
; model looked missing. It protects elevated installers, and this one never is.
RedirectionGuard=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; A running copy is never replaced.
AppMutex={#Mutex}
OutputDir=..\dist
OutputBaseFilename=DEUS-setup
SetupIconFile=..\assets\deus_eye.ico
UninstallDisplayIcon={app}\DEUS.exe
UninstallDisplayName=דאוס
WizardStyle=modern dark
WizardImageFile=..\build\setup_large.png
WizardSmallImageFile=..\build\setup_small.png
; DEUS.exe is already compressed.
Compression=lzma2/fast
SolidCompression=no

[Languages]
Name: "he"; MessagesFile: "compiler:Languages\Hebrew.isl"

[Tasks]
Name: "desktop"; Description: "קיצור דרך בשולחן העבודה"
Name: "startup"; Description: "הפעלה עם Windows, כדי ש""היי דאוס"" יעבוד תמיד"; Flags: unchecked

[Files]
Source: "{#Source}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\דאוס"; Filename: "{app}\DEUS.exe"
Name: "{userdesktop}\דאוס"; Filename: "{app}\DEUS.exe"; Tasks: desktop
Name: "{userstartup}\דאוס"; Filename: "{app}\DEUS.exe"; Tasks: startup

[InstallDelete]
; Clearing the option in a later installation turns it off.
Type: files; Name: "{userstartup}\דאוס.lnk"

[Run]
Filename: "{app}\DEUS.exe"; Description: "הפעלת דאוס"; Flags: nowait postinstall skipifsilent
Filename: "{app}\DEUS.exe"; Flags: nowait; Check: IsUpdate

[Code]
const
  WebViewKey = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebViewPage = 'https://developer.microsoft.com/microsoft-edge/webview2/';

// DEUS passes /UPDATE=1 when it updates itself (src/updates.py).
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

// DEUS starts this installer and then closes, which takes a few seconds.
function InitializeSetup: Boolean;
var
  Tries: Integer;
begin
  Result := True;
  if IsUpdate then
    for Tries := 1 to 100 do begin
      if not CheckForMutexes('{#Mutex}') then
        Break;
      Sleep(200);
    end;
end;

function IsFree(Path: String): Boolean;
begin
  Result := True;
  if FileExists(Path) then
    try
      TFileStream.Create(Path, fmOpenReadWrite or fmShareExclusive).Free;
    except
      Result := False;
    end;
end;

// The launcher part of DEUS.exe removes its temporary files after the window is gone.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tries: Integer;
begin
  Result := '';
  if IsUpdate then
    for Tries := 1 to 100 do begin
      if IsFree(ExpandConstant('{app}\DEUS.exe')) then
        Break;
      Sleep(200);
    end;
end;

function HasWebView: Boolean;
var
  Version: String;
begin
  Result :=
    (RegQueryStringValue(HKLM32, 'SOFTWARE\' + WebViewKey, 'pv', Version) or
     RegQueryStringValue(HKCU, 'Software\' + WebViewKey, 'pv', Version)) and
    (Version <> '') and (Version <> '0.0.0.0');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and not HasWebView then
    if SuppressibleMsgBox('כדי לפתוח את החלון של דאוס חסר במחשב הרכיב WebView2 של Microsoft. לפתוח את דף ההורדה שלו?',
        mbConfirmation, MB_YESNO, IDNO) = IDYES then
      ShellExec('open', WebViewPage, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  Data := ExpandConstant('{localappdata}\DEUS');
  if (CurUninstallStep = usPostUninstall) and DirExists(Data) then
    if SuppressibleMsgBox('למחוק גם את ההגדרות, השיחות, מה שדאוס זוכר עליך ומודלי הדיבור והקול?' + #13#10 +
        'אם תתקין שוב בעתיד, תצטרך להוריד את המודלים מחדש.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;
