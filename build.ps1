param([string]$Python="python")
$ErrorActionPreference="Stop"
Set-Location -LiteralPath $PSScriptRoot
function Invoke-CheckedBuild {
    param([string]$Exe,[string[]]$Options)
    & $Exe @Options
    if ($LASTEXITCODE -ne 0){throw "Build failed ($LASTEXITCODE)"}
}
$work=Join-Path $PWD "Build"
$env:PYINSTALLER_CONFIG_DIR=Join-Path $work "cache"
$csc=Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$icon=Join-Path $PWD "app\web\ace.ico"
$launcher=([string][char]0x7b97)+[char]0x6cd5+[char]0x80fd+[char]0x624b+".exe"
$run=Join-Path $work ([guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $run | Out-Null
Invoke-CheckedBuild $Python @("-B","-m","PyInstaller","--noconfirm","--onedir","--console","--exclude-module","pyreadline3","--exclude-module","readline","--exclude-module","win32api","--exclude-module","win32evtlog","--exclude-module","pywintypes","--log-level","WARN","--name","AlgorithmCore","--icon",$icon,"--specpath",$run,"--workpath","$run\temp","--distpath","$run\dist","app\server.py")
New-Item -ItemType Directory -Path Runtime -Force | Out-Null
Copy-Item -Path "$run\dist\AlgorithmCore\*" -Destination Runtime -Recurse -Force
$flags=@("/nologo","/target:winexe","/codepage:65001","/reference:System.Windows.Forms.dll","/win32icon:$icon")
Invoke-CheckedBuild $csc ($flags+@("/out:$launcher","app\Window.cs"))
Invoke-CheckedBuild $csc ($flags+@("/reference:System.IO.Compression.dll","/reference:System.IO.Compression.FileSystem.dll","/out:Runtime\Install.exe","app\Install.cs"))
$sslData=& $Python -c "import ssl,pathlib; print(pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
if (Test-Path -LiteralPath $sslData) {
    if ((Get-FileHash -LiteralPath $sslData).Hash -ne 'C916CE1B14ED8CA69E9B5C9FAB22799A900DD610D6D4EC9B1347F4FD48E53718') {throw 'Unexpected TLS resource'}
    Copy-Item -LiteralPath $sslData -Destination Runtime/_internal
}
Invoke-CheckedBuild ".\Runtime\AlgorithmCore.exe" @("--verify")
Write-Output "Verified $launcher"

