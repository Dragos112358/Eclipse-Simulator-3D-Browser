$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$OriginalDir = Join-Path $Root 'backend/original'
$ServerDestination = Join-Path $OriginalDir 'Server.py'
$LicenseDestination = Join-Path $OriginalDir 'LICENSE'
$BaseUrl = 'https://raw.githubusercontent.com/Dragos112358/Eclipse-Simulator-3D/ac1f038b2a91e40f60824c37e2bbdb77f0c949f6'
$ExpectedServer = 'e8f7cbfc3af7f10dfc4f57bba3780ea606ffc4d4'
$ExpectedLicense = 'de0586d6530c49bb2ef2bb95811450b2a2479851'

New-Item -ItemType Directory -Force -Path $OriginalDir | Out-Null
Invoke-WebRequest -Uri "$BaseUrl/Server/Server.py" -OutFile $ServerDestination
Invoke-WebRequest -Uri "$BaseUrl/LICENSE" -OutFile $LicenseDestination

function Get-GitBlobSha1([string]$Path) {
  $Bytes = [System.IO.File]::ReadAllBytes($Path)
  $Header = [System.Text.Encoding]::UTF8.GetBytes("blob $($Bytes.Length)`0")
  $Combined = [byte[]]::new($Header.Length + $Bytes.Length)
  [Array]::Copy($Header, 0, $Combined, 0, $Header.Length)
  [Array]::Copy($Bytes, 0, $Combined, $Header.Length, $Bytes.Length)
  $Sha1 = [System.Security.Cryptography.SHA1]::Create()
  return ([BitConverter]::ToString($Sha1.ComputeHash($Combined))).Replace('-', '').ToLowerInvariant()
}

$ActualServer = Get-GitBlobSha1 $ServerDestination
$ActualLicense = Get-GitBlobSha1 $LicenseDestination
if ($ActualServer -ne $ExpectedServer -or $ActualLicense -ne $ExpectedLicense) {
  Remove-Item $ServerDestination, $LicenseDestination -Force
  throw "Upstream hash mismatch. Server.py=$ActualServer; LICENSE=$ActualLicense"
}
Write-Host "Fetched and verified pinned upstream source and license: $OriginalDir"
