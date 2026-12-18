$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '../..')
python -m companion.desktop.icon
if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed' }
python -m PyInstaller --icon build/svinka.ico --noconfirm --clean --onedir --windowed --name SvinkaCompanion --paths . --hidden-import keyring.backends.Windows --hidden-import pystray._win32 packaging/desktop_entry.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
$p = Start-Process -FilePath (Join-Path $PWD 'dist/SvinkaCompanion/SvinkaCompanion.exe') -ArgumentList '--self-test' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw 'Frozen smoke test failed' }
$compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($compiler) { $iscc = $compiler.Source } else { $iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe' }
if (-not (Test-Path $iscc)) { throw 'Install Inno Setup 6 to create the installer' }
& $iscc (Join-Path $PWD 'packaging/windows/svinka.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed' }

$installer = 'dist/installer/SvinkaCompanion-Setup.exe'
$hash = (Get-FileHash -Algorithm SHA256 -Path $installer).Hash
Set-Content -Encoding ascii -Path "$installer.sha256" -Value "$hash  SvinkaCompanion-Setup.exe"
Write-Output "SvinkaCompanion-Setup.exe SHA256 $hash"
