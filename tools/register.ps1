<#
.SYNOPSIS
  Register the SwPy add-in for the current user (no admin rights needed).
.DESCRIPTION
  Writes the COM class registrations under HKCU\Software\Classes (what regasm /codebase
  would write to HKLM) plus the SOLIDWORKS add-in keys under HKCU.
  SOLIDWORKS must run non-elevated to see per-user COM classes.
.PARAMETER Dll
  Path to the actual HostSolidWorks.Runtime.Probe2.dll.
.PARAMETER Unregister
  Remove all keys written by this script.
#>
param(
    [string]$Dll,
    [switch]$Unregister
)
$ErrorActionPreference = 'Stop'

$AddInClsid = '{8E2D37B6-524E-49CB-B018-89AC1A56A635}'
$ComClasses = @(
    @{ Clsid = $AddInClsid;                              ProgId = 'HostSolidWorks.RuntimeProbe2';      Class = 'SwPy.SwPyAddIn' }
)
$Title = 'Host SolidWorks Runtime'
$Desc  = 'Embedded CPython runtime'

$classes = 'HKCU:\Software\Classes'
$swKeys = @("HKCU:\Software\SolidWorks\AddIns\$AddInClsid", "HKCU:\Software\SolidWorks\AddInsStartup\$AddInClsid")

if ($Unregister) {
    $keys = $swKeys + ($ComClasses | ForEach-Object { "$classes\CLSID\$($_.Clsid)", "$classes\$($_.ProgId)" })
    foreach ($k in $keys) { if (Test-Path $k) { Remove-Item $k -Recurse -Force; "removed $k" } }
    return
}

if (!$Dll) { throw 'Specify -Dll with the actual runtime DLL path.' }
$Dll = (Resolve-Path $Dll).Path
$asm = [Reflection.AssemblyName]::GetAssemblyName($Dll)
$codeBase = 'file:///' + ($Dll -replace '\\', '/')

if ($codeBase.Length -gt 129) { throw "CodeBase length $($codeBase.Length) exceeds the observed SOLIDWORKS 2026 SP4.1 limit of 129; choose a shorter path." }

function Set-Key($path, [hashtable]$values) {
    if (-not (Test-Path $path)) { New-Item -Path $path -Force | Out-Null }
    foreach ($name in $values.Keys) {
        $v = $values[$name]
        if ($name -eq '(default)') { Set-Item -Path $path -Value $v }
        elseif ($v -is [int]) { New-ItemProperty -Path $path -Name $name -Value $v -PropertyType DWord -Force | Out-Null }
        else { New-ItemProperty -Path $path -Name $name -Value $v -PropertyType String -Force | Out-Null }
    }
}

# COM classes (equivalent of regasm /codebase, per user)
foreach ($c in $ComClasses) {
    $clsid = $c.Clsid
    Set-Key "$classes\$($c.ProgId)"        @{ '(default)' = $c.Class }
    Set-Key "$classes\$($c.ProgId)\CLSID"  @{ '(default)' = $clsid }
    Set-Key "$classes\CLSID\$clsid"        @{ '(default)' = $c.Class }
    Set-Key "$classes\CLSID\$clsid\ProgId" @{ '(default)' = $c.ProgId }
    Set-Key "$classes\CLSID\$clsid\Implemented Categories\{62C8FE65-4EBB-45E7-B440-6E39B2CDBF29}" @{}
    $inproc = @{ 'Class' = $c.Class; 'Assembly' = $asm.FullName; 'RuntimeVersion' = 'v4.0.30319'; 'CodeBase' = $codeBase }
    Set-Key "$classes\CLSID\$clsid\InprocServer32" ($inproc + @{ '(default)' = 'mscoree.dll'; 'ThreadingModel' = 'Both' })
    Set-Key "$classes\CLSID\$clsid\InprocServer32\$($asm.Version)" $inproc
    "Registered $($c.ProgId) $clsid"
}

# SOLIDWORKS add-in entries
Set-Key $swKeys[0] @{ '(default)' = 1; 'Title' = $Title; 'Description' = $Desc }
Set-Key $swKeys[1] @{ '(default)' = 0 }

"-> $Dll"
