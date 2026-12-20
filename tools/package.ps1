<# Build a headless runtime archive from this checkout. No installation or registration. #>
param(
    [Parameter(Mandatory=$true)][string]$SwInstallDir,
    [string]$Label = "local"
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$SwInstallDir = (Resolve-Path $SwInstallDir).Path
$dist = Join-Path $root 'dist'
$build = Join-Path $dist 'runtime-build'
if (Test-Path $build) { Remove-Item $build -Recurse -Force }
dotnet build (Join-Path $root 'src/SwPy.AddIn/SwPy.AddIn.csproj') -c Release "-p:SwInstallDir=$SwInstallDir" -o $build --nologo
if ($LASTEXITCODE -ne 0) { throw 'Runtime build failed' }
$dll = 'HostSolidWorks.Runtime.Probe2.dll'
# Assembly versions always have four parts; the release uses the project's three (SemVer).
$version = [Reflection.AssemblyName]::GetAssemblyName((Join-Path $build $dll)).Version.ToString(3)
$source = git -C $root rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve source revision' }
$dirty = [bool](git -C $root status --porcelain --untracked-files=normal)
$name = "swpy-runtime-$version-$Label-win-x64"
$stage = Join-Path $dist $name
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
Copy-Item (Join-Path $build $dll), (Join-Path $build 'Python.Runtime.dll') $stage
Copy-Item (Join-Path $build 'python') $stage -Recurse
Copy-Item (Join-Path $root 'LICENSE'), (Join-Path $root 'THIRD-PARTY-NOTICES.md'), (Join-Path $root 'README.md') $stage
Copy-Item (Join-Path $root 'tools/register.ps1') $stage
$nuget = if ($env:NUGET_PACKAGES) { $env:NUGET_PACKAGES } else { Join-Path $env:USERPROFILE '.nuget/packages' }
Copy-Item (Join-Path $nuget 'pythonnet/3.2.0/LICENSE') (Join-Path $stage 'LICENSE-pythonnet')
$interop = @(Get-ChildItem $build -File | Where-Object { $_.Name -match '^SolidWorks\.Interop\..*\.dll$|^Interop\.SWEdmLib\.dll$' } | Sort-Object Name | ForEach-Object { [Reflection.AssemblyName]::GetAssemblyName($_.FullName).FullName })
if ($interop.Count -eq 0) { throw 'Missing build interop assemblies' }
@{ version=$version; source=$source; dirty=$dirty; architecture='win-x64'; interop=$interop; progId='HostSolidWorks.RuntimeProbe2' } | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $stage 'manifest.json') -Encoding utf8
$zip = Join-Path $dist "$name.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  $name.zip" | Set-Content "$zip.sha256" -Encoding ascii
Write-Output $zip
Write-Output "SHA-256 $hash"
