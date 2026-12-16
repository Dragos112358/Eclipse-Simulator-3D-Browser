#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$Restore,
    [string]$FrontendRoot = ''
)

$ErrorActionPreference = 'Stop'

# Resolve the frontend folder after parameter binding. Some Windows PowerShell
# hosts evaluate a $PSScriptRoot parameter default as an empty string.
if ([string]::IsNullOrWhiteSpace($FrontendRoot)) {
    $scriptPath = $PSCommandPath
    if ([string]::IsNullOrWhiteSpace($scriptPath)) {
        $scriptPath = $MyInvocation.MyCommand.Path
    }
    if ([string]::IsNullOrWhiteSpace($scriptPath)) {
        throw 'Cannot determine the script folder. Run this .ps1 file directly from the frontend folder.'
    }
    $FrontendRoot = Split-Path -Parent $scriptPath
}
if ([string]::IsNullOrWhiteSpace($FrontendRoot)) {
    throw 'FrontendRoot is empty. Run this script from the frontend folder or pass -FrontendRoot.'
}
if (!(Test-Path -LiteralPath $FrontendRoot -PathType Container)) {
    throw "Frontend folder does not exist: $FrontendRoot"
}
$Frontend = [System.IO.Path]::GetFullPath($FrontendRoot)
$Source = Join-Path $Frontend 'src'
$AppPath = Join-Path $Source 'App.tsx'
$CssPath = Join-Path $Source 'simulator-menus.css'
$BackupRoot = Join-Path $Frontend 'Saved\CameraPerspectivesBackup'

function Write-Utf8NoBom([string]$Path, [string]$Value) {
    $encoding = New-Object -TypeName System.Text.UTF8Encoding -ArgumentList @($false)
    [System.IO.File]::WriteAllText($Path, $Value, $encoding)
}

function Replace-ExactlyOnce([string]$Content, [string]$Old, [string]$New, [string]$Description) {
    $count = 0
    $position = 0
    while (($found = $Content.IndexOf($Old, $position, [System.StringComparison]::Ordinal)) -ge 0) {
        $count++
        $position = $found + $Old.Length
    }
    if ($count -ne 1) {
        throw "Patch stopped safely: '$Description' expected one exact match, found $count. Your frontend source may have changed; no files were written."
    }
    return $Content.Replace($Old, $New)
}

if (!(Test-Path -LiteralPath $Source -PathType Container)) {
    throw "Can't find '$Source'. Extract this script into the frontend folder (the folder containing src/App.tsx), or pass -FrontendRoot."
}

if ($Restore) {
    $latest = Get-ChildItem -LiteralPath $BackupRoot -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if (!$latest) { throw "No saved backup found in '$BackupRoot'." }
    $backupApp = Join-Path $latest.FullName 'App.tsx'
    $backupCss = Join-Path $latest.FullName 'simulator-menus.css'
    if (!(Test-Path $backupApp) -or !(Test-Path $backupCss)) {
        throw "The newest backup '$($latest.FullName)' is incomplete; nothing was restored."
    }
    Copy-Item -LiteralPath $backupApp -Destination $AppPath -Force
    Copy-Item -LiteralPath $backupCss -Destination $CssPath -Force
    Write-Host "Restored original frontend files from $($latest.Name)." -ForegroundColor Green
    exit 0
}

if (!(Test-Path -LiteralPath $AppPath -PathType Leaf)) { throw "Missing frontend file: $AppPath" }
if (!(Test-Path -LiteralPath $CssPath -PathType Leaf)) { throw "Missing frontend file: $CssPath" }

$app = [System.IO.File]::ReadAllText($AppPath)
$css = [System.IO.File]::ReadAllText($CssPath)
# Normalize line endings for deterministic source-anchor matching on Windows and Linux.
$app = $app.Replace("`r`n", "`n").Replace("`r", "`n")
$css = $css.Replace("`r`n", "`n").Replace("`r", "`n")
if ($app.Contains('CAMERA_MODE_OPTIONS') -and $app.Contains('camera-menu-panel')) {
    throw 'The six-camera menu appears to be already installed. No files were changed.'
}
$app = Replace-ExactlyOnce $app "import { useCallback, useEffect, useRef, useState } from 'react';" "import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react';" 'React CSS type import'

# 1) Expand the type to the six browser camera modes.
$oldModeType = "type CameraMode = 'ground' | 'overhead';"
$newModeType = @'
type CameraMode = 'fpv' | 'follow' | 'cinematic' | 'overhead' | 'leo' | 'geo';
type CameraModeOption = { id: CameraMode; number: string; title: string; description: string; accent: string };
'@
$app = Replace-ExactlyOnce $app $oldModeType $newModeType 'CameraMode type'

# 2) Add camera presets and the six visible menu labels.
$oldPresets = @'
const OVERHEAD_CAMERA_MAX_HEIGHT_M = 20_000_000;
'@
$newPresets = @'
const OVERHEAD_CAMERA_MAX_HEIGHT_M = 20_000_000;
const FPV_CAMERA_HEIGHT_M = 1.6;
const FOLLOW_CAMERA_DISTANCE_M = GROUND_CAMERA_DISTANCE_M;
const FOLLOW_CAMERA_HEIGHT_M = GROUND_CAMERA_HEIGHT_M;
const CINEMATIC_CAMERA_DISTANCE_M = 1_500;
const CINEMATIC_CAMERA_HEIGHT_M = 620;
const LEO_ORBIT_ALTITUDE_M = 400_000;
const LEO_ORBIT_PERIOD_SECONDS = 5_400;
const GEO_ORBIT_ALTITUDE_M = 35_786_000;
const GEO_ORBIT_PERIOD_SECONDS = 86_164;
const CAMERA_MODE_OPTIONS: CameraModeOption[] = [
  { id: 'fpv', number: '01', title: 'Cockpit Mode (FPV)', description: 'First-person view from the drone cockpit.', accent: '#ff777d' },
  { id: 'follow', number: '02', title: 'Standard Mode (Follow)', description: 'Smooth chase camera behind the drone.', accent: '#72ee83' },
  { id: 'cinematic', number: '03', title: 'Cinematic Orbit', description: 'Wide, distant and oblique cinematic framing.', accent: '#ffe071' },
  { id: 'overhead', number: '04', title: 'Satellite View (Zenith)', description: 'Vertical nadir view for maps and eclipse paths.', accent: '#72c5ff' },
  { id: 'leo', number: '05', title: 'Low Earth Orbit (LEO · 400 km)', description: 'Orbital camera platform at 400 km altitude.', accent: '#da8bff' },
  { id: 'geo', number: '06', title: 'Geostationary Orbit (35,786 km)', description: 'High-altitude global camera perspective.', accent: '#ffc15c' },
];
'@
$app = Replace-ExactlyOnce $app $oldPresets $newPresets 'camera presets'

# 3) Add refs for orbit camera timing and select Follow as the initial view.
$oldCameraRefs = @'
  const cameraModeRef = useRef<CameraMode>('ground');
  const groundCameraDistanceRef = useRef(GROUND_CAMERA_DISTANCE_M);
  const overheadCameraHeightRef = useRef(OVERHEAD_CAMERA_HEIGHT_M);
'@
$newCameraRefs = @'
  const cameraModeRef = useRef<CameraMode>('follow');
  const groundCameraDistanceRef = useRef(FOLLOW_CAMERA_DISTANCE_M);
  const overheadCameraHeightRef = useRef(OVERHEAD_CAMERA_HEIGHT_M);
  const orbitLongitudeRef = useRef<number | null>(null);
  const orbitLastTimestampRef = useRef<number | null>(null);
'@
$app = Replace-ExactlyOnce $app $oldCameraRefs $newCameraRefs 'camera refs'

$oldCameraState = "  const [cameraMode, setCameraMode] = useState<CameraMode>('ground');"
$newCameraState = @'
  const [cameraMode, setCameraMode] = useState<CameraMode>('follow');
  const [cameraMenuOpen, setCameraMenuOpen] = useState(false);
'@
$app = Replace-ExactlyOnce $app $oldCameraState $newCameraState 'camera React state'

# 4) Replace the old two-state toggle with a six-mode selector and menu opener.
$oldCameraCallbacks = @'
  const toggleCameraMode = useCallback(() => {
    const next: CameraMode = cameraModeRef.current === 'ground' ? 'overhead' : 'ground';
    cameraModeRef.current = next;
    setCameraMode(next);
  }, []);
'@
$newCameraCallbacks = @'
  const selectCameraMode = useCallback((mode: CameraMode) => {
    const viewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!viewer || viewer.isDestroyed() || !state) {
      setMapNotice('The 3D camera is still initializing. Try again when the globe is online.');
      return;
    }
    cameraModeRef.current = mode;
    orbitLongitudeRef.current = (mode === 'leo' || mode === 'geo') ? state.longitude : null;
    orbitLastTimestampRef.current = null;
    setCameraMode(mode);
    setCameraMenuOpen(false);
    setMapNotice('');
    viewer.scene.requestRender();
  }, []);

  const toggleCameraMenu = useCallback(() => {
    setCameraMenuOpen((open) => !open);
    setMainMenuOpen(false);
  }, []);
'@
$app = Replace-ExactlyOnce $app $oldCameraCallbacks $newCameraCallbacks 'camera selection callbacks'

# 5) Route the existing main-menu Camera Perspectives item to the new panel.
$oldMainMenu = @'
    if (entry.id === 'export') {
      openVideoExport();
      return;
    }
    if (entry.id === 'exit') {
'@
$newMainMenu = @'
    if (entry.id === 'export') {
      openVideoExport();
      return;
    }
    if (entry.id === 'camera') {
      setCameraMenuOpen(true);
      return;
    }
    if (entry.id === 'exit') {
'@
$app = Replace-ExactlyOnce $app $oldMainMenu $newMainMenu 'main menu route'

# 6) Replace only the camera-pose branch inside the current Cesium preUpdate loop.
$branchStart = $app.IndexOf("          } else if (cameraModeRef.current === 'ground') {", [System.StringComparison]::Ordinal)
$branchEndMarker = '          // Convert the moving drone and its local camera axes into the fixed'
if ($branchStart -lt 0) {
    throw 'Patch stopped safely: could not locate the start of the Cesium camera-pose branch. No files were written.'
}
$branchEnd = $app.IndexOf($branchEndMarker, $branchStart, [System.StringComparison]::Ordinal)
if ($branchEnd -lt 0) {
    throw 'Patch stopped safely: could not locate the end of the Cesium camera-pose branch. No files were written.'
}
$newBranch = @'
          } else {
            const activeMode = cameraModeRef.current;
            if (activeMode === 'leo' || activeMode === 'geo') {
              // Orbit view is positioned in the drone's local ENU frame, then
              // transformed into the fixed launch camera frame below.
              const orbitAltitude = activeMode === 'leo' ? LEO_ORBIT_ALTITUDE_M : GEO_ORBIT_ALTITUDE_M;
              const orbitPeriod = activeMode === 'leo' ? LEO_ORBIT_PERIOD_SECONDS : GEO_ORBIT_PERIOD_SECONDS;
              const now = timestamp;
              const previousOrbitTime = orbitLastTimestampRef.current ?? now;
              const orbitDt = clamp((now - previousOrbitTime) / 1000, 0, 0.1);
              orbitLastTimestampRef.current = now;
              if (orbitLongitudeRef.current === null) orbitLongitudeRef.current = state.longitude;
              orbitLongitudeRef.current = wrapLongitude(orbitLongitudeRef.current + (360 / orbitPeriod) * orbitDt);

              const orbitPosition = Cartesian3.fromDegrees(
                orbitLongitudeRef.current,
                0,
                orbitAltitude,
              );
              const inverseDroneFrame = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
              const orbitPositionEnu = Matrix4.multiplyByPoint(inverseDroneFrame, orbitPosition, new Cartesian3());
              const targetAtSurface = Matrix4.multiplyByPoint(
                inverseDroneFrame,
                Cartesian3.fromDegrees(state.longitude, state.latitude, 0),
                new Cartesian3(),
              );
              cameraOffsetEnu = Cartesian3.clone(orbitPositionEnu, new Cartesian3());
              directionEnu = Cartesian3.normalize(
                Cartesian3.subtract(targetAtSurface, orbitPositionEnu, new Cartesian3()),
                new Cartesian3(),
              );
              const orbitEnuFrame = Transforms.eastNorthUpToFixedFrame(orbitPosition, Ellipsoid.WGS84, new Matrix4());
              upEnu = Matrix4.multiplyByPointAsVector(
                inverseDroneFrame,
                Matrix4.getColumn(orbitEnuFrame, 2, new Cartesian3()),
                new Cartesian3(),
              );
              if (Cartesian3.magnitudeSquared(directionEnu) < 1e-12) directionEnu = new Cartesian3(0, 0, -1);
              if (Cartesian3.magnitudeSquared(upEnu) < 1e-12) upEnu = new Cartesian3(0, 1, 0);
              Cartesian3.normalize(upEnu, upEnu);
            } else if (activeMode === 'overhead') {
              cameraOffsetEnu = new Cartesian3(0, 0, overheadCameraHeightRef.current);
              directionEnu = new Cartesian3(0, 0, -1);
              upEnu = new Cartesian3(0, 1, 0);
            } else {
              const isFpv = activeMode === 'fpv';
              const isCinematic = activeMode === 'cinematic';
              const distance = isFpv ? 0 : isCinematic
                ? CINEMATIC_CAMERA_DISTANCE_M
                : groundCameraDistanceRef.current;
              const cameraPitch = isFpv
                ? clamp(state.pitch, CesiumMath.toRadians(GROUND_CAMERA_MIN_PITCH_DEG), CesiumMath.toRadians(GROUND_CAMERA_MAX_PITCH_DEG))
                : isCinematic ? CesiumMath.toRadians(-20)
                  : clamp(
                      CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG) + state.pitch,
                      CesiumMath.toRadians(GROUND_CAMERA_MIN_PITCH_DEG),
                      CesiumMath.toRadians(GROUND_CAMERA_MAX_PITCH_DEG),
                    );
              const yaw = state.heading + (isCinematic ? CesiumMath.toRadians(18) : 0);
              cameraOffsetEnu = new Cartesian3(
                -Math.sin(yaw) * distance,
                -Math.cos(yaw) * distance,
                isFpv ? FPV_CAMERA_HEIGHT_M : isCinematic ? CINEMATIC_CAMERA_HEIGHT_M : FOLLOW_CAMERA_HEIGHT_M,
              );
              const cosPitch = Math.cos(cameraPitch);
              const sinPitch = Math.sin(cameraPitch);
              directionEnu = new Cartesian3(
                Math.sin(yaw) * cosPitch,
                Math.cos(yaw) * cosPitch,
                sinPitch,
              );
              upEnu = new Cartesian3(
                -Math.sin(yaw) * sinPitch,
                -Math.cos(yaw) * sinPitch,
                cosPitch,
              );
            }
          }
'@
$app = $app.Substring(0, $branchStart) + $newBranch + $app.Substring($branchEnd)

# 7) Replace the two-way toolbar control with a button that opens the picker.
$oldToolbar = @'
          <button type="button" className={`tool-button ${cameraMode === 'ground' ? 'selected' : ''}`} onClick={toggleCameraMode} title={cameraMode === 'ground' ? 'Switch to 90° top-down view' : 'Switch to ground-level view'}>
            <span className="tool-icon"><Icon name="view"/></span>
            <span className="tool-caption">{cameraMode === 'ground' ? 'GROUND VIEW' : 'TOP VIEW'}</span>
          </button>
'@
$newToolbar = @'
          <button type="button" className={`tool-button ${cameraMenuOpen ? 'selected' : ''}`} onClick={toggleCameraMenu} title="Open the six camera perspectives">
            <span className="tool-icon"><Icon name="view"/></span>
            <span className="tool-caption">CAMERA · {cameraMode.toUpperCase()}</span>
          </button>
'@
$app = Replace-ExactlyOnce $app $oldToolbar $newToolbar 'toolbar camera button'

# 8) Add the responsive, selectable six-camera menu to the app's overlay layer.
$oldMenuAnchor = '      {locationPlacementOpen && ('
$newMenuBlock = @'
      {cameraMenuOpen && (
        <div className="camera-menu-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setCameraMenuOpen(false);
        }}>
          <section className="camera-menu-panel" role="dialog" aria-modal="true" aria-labelledby="camera-menu-title">
            <header className="camera-menu-header">
              <div><span className="camera-menu-eyebrow">SIMULATOR · OPTICAL SYSTEM</span><h2 id="camera-menu-title">CAMERA PERSPECTIVES</h2></div>
              <button type="button" className="camera-menu-close" onClick={() => setCameraMenuOpen(false)} aria-label="Close camera menu">×</button>
            </header>
            <div className="camera-menu-status"><span className="camera-status-dot"/><span>ACTIVE MODE</span>
              <strong>{CAMERA_MODE_OPTIONS.find((option) => option.id === cameraMode)?.title ?? cameraMode.toUpperCase()}</strong>
            </div>
            <div className="camera-mode-list">
              {CAMERA_MODE_OPTIONS.map((option) => (
                <button key={option.id} type="button"
                  className={`camera-mode-option ${cameraMode === option.id ? 'active' : ''}`}
                  onClick={() => selectCameraMode(option.id)} aria-pressed={cameraMode === option.id}
                  style={{ '--camera-accent': option.accent } as CSSProperties}>
                  <span className="camera-mode-accent"/><span className="camera-mode-number">{option.number}</span>
                  <span className="camera-mode-copy"><strong>{option.title}</strong><small>{option.description}</small></span>
                  <span className="camera-mode-check">{cameraMode === option.id ? '✓' : '›'}</span>
                </button>
              ))}
            </div>
            <footer className="camera-menu-footer"><span>ESC TO CLOSE</span><span>CESIUM 3D CAMERA</span></footer>
          </section>
        </div>
      )}

      {locationPlacementOpen && (
'@
$app = Replace-ExactlyOnce $app $oldMenuAnchor $newMenuBlock 'camera menu JSX'

# 9) Keep the camera state label accurate now that there are six perspectives.
$app = Replace-ExactlyOnce $app "{cameraMode === 'ground' ? 'SURFACE' : 'NADIR · 90°'}" "{cameraMode === 'overhead' ? 'NADIR · 90°' : cameraMode.toUpperCase()}" 'camera HUD label'

# 10) Allow Escape to close the panel.
$oldEffect = @'
  useEffect(() => {
    setCloudImageryDateRef.current?.(date);
  }, [date]);
'@
$newEffect = @'
  useEffect(() => {
    if (!cameraMenuOpen) return undefined;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setCameraMenuOpen(false);
    };
    document.addEventListener('keydown', onEscape);
    return () => document.removeEventListener('keydown', onEscape);
  }, [cameraMenuOpen]);

  useEffect(() => {
    setCloudImageryDateRef.current?.(date);
  }, [date]);
'@
$app = Replace-ExactlyOnce $app $oldEffect $newEffect 'Escape close handler'

# 11) Add styles. No other frontend stylesheet is touched.
$cssAddition = @'

/* Six-perspective camera selector */
.camera-menu-backdrop{position:fixed;inset:0;z-index:120;display:grid;place-items:center;padding:clamp(12px,3vw,36px);background:rgba(3,8,18,.38);backdrop-filter:blur(3px)}
.camera-menu-panel{width:min(440px,calc(100vw - 24px));max-height:min(690px,calc(100vh - 24px));overflow:auto;color:#eef4ff;background:rgba(35,38,55,.97);border:1px solid rgba(148,173,211,.22);box-shadow:0 24px 80px rgba(0,0,0,.48);border-radius:4px;animation:camera-menu-in .16s ease-out}
@keyframes camera-menu-in{from{opacity:0;transform:translateY(8px) scale(.985)}to{opacity:1;transform:translateY(0) scale(1)}}
.camera-menu-header{min-height:54px;display:flex;align-items:center;justify-content:space-between;padding:11px 16px;background:rgba(79,81,103,.96);border-bottom:1px solid rgba(255,255,255,.07)}
.camera-menu-eyebrow{display:block;margin-bottom:3px;color:#9daac7;font:600 8px/1.2 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.16em}
.camera-menu-header h2{margin:0;color:#edf2ff;font:700 14px/1.25 Inter,system-ui,sans-serif;letter-spacing:.025em}
.camera-menu-close{width:30px;height:30px;border:0;color:#ff5158;background:transparent;cursor:pointer;font:700 21px/1 system-ui,sans-serif}
.camera-menu-close:hover{color:#fff;background:rgba(255,255,255,.08)}
.camera-menu-status{min-height:35px;display:flex;align-items:center;gap:8px;padding:0 17px;color:#95a4c1;font:600 9px ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.1em;border-bottom:1px solid rgba(255,255,255,.07)}
.camera-menu-status strong{margin-left:auto;max-width:62%;overflow:hidden;color:#7ce1f0;font:700 9px ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.04em;text-overflow:ellipsis;white-space:nowrap}
.camera-status-dot{width:6px;height:6px;border-radius:50%;background:#5ce5a2;box-shadow:0 0 9px rgba(92,229,162,.7)}
.camera-mode-list{display:grid;gap:7px;padding:13px 15px 11px}
.camera-mode-option{position:relative;min-height:58px;display:grid;grid-template-columns:5px 25px minmax(0,1fr) 18px;align-items:center;gap:10px;padding:7px 10px 7px 0;overflow:hidden;border:1px solid rgba(191,205,228,.55);border-radius:3px;color:#edf1fa;text-align:left;background:rgba(92,94,112,.58);cursor:pointer;transition:background .14s ease,border-color .14s ease,transform .14s ease}
.camera-mode-option:hover{background:rgba(110,119,145,.72);border-color:var(--camera-accent);transform:translateX(2px)}
.camera-mode-option.active{background:rgba(42,72,91,.83);border-color:var(--camera-accent);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--camera-accent) 28%,transparent)}
.camera-mode-accent{align-self:stretch;width:5px;background:var(--camera-accent);box-shadow:0 0 10px color-mix(in srgb,var(--camera-accent) 55%,transparent)}
.camera-mode-number{color:#aab6cb;font:700 9px ui-monospace,SFMono-Regular,Menlo,monospace}
.camera-mode-copy{min-width:0;display:grid;gap:3px}
.camera-mode-copy strong{overflow:hidden;color:#f5f7fc;font:700 11px/1.25 Inter,system-ui,sans-serif;text-overflow:ellipsis;white-space:nowrap}
.camera-mode-copy small{color:#c1c8d6;font:400 9px/1.3 Inter,system-ui,sans-serif}
.camera-mode-check{color:var(--camera-accent);font:700 15px system-ui,sans-serif;text-align:center}
.camera-menu-footer{display:flex;justify-content:space-between;padding:8px 17px 11px;color:#75839e;font:600 8px ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.1em;border-top:1px solid rgba(255,255,255,.07)}
@media(max-width:560px){.camera-menu-panel{width:min(430px,calc(100vw - 18px))}.camera-mode-list{padding:10px;gap:6px}.camera-mode-option{min-height:54px;grid-template-columns:4px 21px minmax(0,1fr) 16px;gap:8px}.camera-mode-copy strong{white-space:normal}}
'@
if ($css.Contains('.camera-menu-panel')) { throw 'Camera menu CSS already exists. No files were written.' }
$css = $css + $cssAddition

# Last integrity checks: abort before writing if a critical element is missing.
$required = @(
    'id: ''fpv''', 'id: ''follow''', 'id: ''cinematic''',
    'id: ''overhead''', 'id: ''leo''', 'id: ''geo''',
    'onClick={toggleCameraMenu}', 'onClick={() => selectCameraMode(option.id)}',
    'if (entry.id === ''camera'')', 'onDronePreUpdate = stepDrone;'
)
foreach ($marker in $required) {
    if (!$app.Contains($marker)) { throw "Patch validation failed at '$marker'. No files were written." }
}

# Backup both originals first, then write the two transformed files.
$stamp = Get-Date -Format 'yyyyMMdd-HHmmssfff'
$backupFolder = Join-Path $BackupRoot $stamp
New-Item -ItemType Directory -Path $backupFolder -Force | Out-Null
Copy-Item -LiteralPath $AppPath -Destination (Join-Path $backupFolder 'App.tsx')
Copy-Item -LiteralPath $CssPath -Destination (Join-Path $backupFolder 'simulator-menus.css')

try {
    Write-Utf8NoBom $AppPath $app
    Write-Utf8NoBom $CssPath $css
}
catch {
    Copy-Item -LiteralPath (Join-Path $backupFolder 'App.tsx') -Destination $AppPath -Force
    Copy-Item -LiteralPath (Join-Path $backupFolder 'simulator-menus.css') -Destination $CssPath -Force
    throw "Install failed. The original source files have been restored from backup. Details: $($_.Exception.Message)"
}

Write-Host ''
Write-Host 'Six camera perspectives installed.' -ForegroundColor Green
Write-Host 'Open the CAMERA button in the toolbar, or MENU > Camera Perspectives.' -ForegroundColor Cyan
Write-Host "Original source backup: $backupFolder" -ForegroundColor Yellow
Write-Host 'Restart the frontend dev server if it was already running.' -ForegroundColor Yellow
Write-Host 'To undo: run this script again with -Restore.' -ForegroundColor Gray
