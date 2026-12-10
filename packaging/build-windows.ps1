param(
    [string]$OutputZip = "dist/GogLibraryApp-Windows-x64.zip"
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$zip = [IO.Path]::GetFullPath((Join-Path $root $OutputZip))
$staging = Join-Path ([IO.Path]::GetTempPath()) ("goglibraryapp-build-" + [Guid]::NewGuid())
$app = Join-Path $staging 'GogLibraryApp'
$runtime = Join-Path $app '.goglibraryapp-runtime'

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code $LASTEXITCODE."
    }
}

try {
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    $version = & python.exe -c "import platform; print(platform.python_version())"
    if ($LASTEXITCODE -ne 0 -or $version -notmatch '^3\.\d+\.\d+$') {
        throw 'A supported x64 Python release is required to build GogLibraryApp.'
    }

    $pythonZip = Join-Path $staging 'python.zip'
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -UseBasicParsing -Uri "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip" -OutFile $pythonZip
    Expand-Archive -Path $pythonZip -DestinationPath $runtime
    $pythonPathConfig = Get-ChildItem -Path $runtime -Filter 'python*._pth' | Select-Object -First 1
    if (-not $pythonPathConfig) { throw 'Python path configuration is missing.' }
    $importPaths = @(Get-Content -LiteralPath $pythonPathConfig.FullName) + '..'
    Set-Content -LiteralPath $pythonPathConfig.FullName -Value $importPaths -Encoding ASCII

    Invoke-Checked python.exe @('-m', 'pip', 'install', '--target', $runtime, '-r', (Join-Path $root 'requirements.txt'))

    foreach ($name in @('assets', 'packaging', 'goglibraryapp_backend.py', 'goglibraryapp_settings.py', 'goglibraryapp_updater.py', 'goglibraryapp_window.py', 'gogrepoc.py', 'LICENSE-gogrepoc.txt', 'README.md', 'requirements.txt', 'Setup-GogLibraryApp.cmd', 'Start-GogLibraryApp.cmd')) {
        Copy-Item -LiteralPath (Join-Path $root $name) -Destination $app -Recurse
    }
    $framework = [Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
    $compiler = Join-Path $framework 'csc.exe'
    $launcher = Join-Path $app 'GogLibraryApp.exe'
    $icon = Join-Path $app 'assets/goglibraryapp.ico'
    Invoke-Checked $compiler @('/nologo', '/target:winexe', '/reference:System.Windows.Forms.dll',
        "/out:$launcher", "/win32icon:$icon", (Join-Path $PSScriptRoot 'launcher.cs'))

    Push-Location $app
    try {
        $python = Join-Path $runtime 'python.exe'
        Invoke-Checked $python @('-B', '-c', "import clr, html5lib, requests, psutil; from pathlib import Path; from goglibraryapp_backend import Backend; assert Backend().settings_info()['version']['number']; from goglibraryapp_window import HOME; assert HOME; dlls = Path('.goglibraryapp-runtime/webview/lib'); clr.AddReference(str((dlls / 'Microsoft.Web.WebView2.Core.dll').resolve())); clr.AddReference(str((dlls / 'Microsoft.Web.WebView2.WinForms.dll').resolve())); from Microsoft.Web.WebView2.WinForms import WebView2")
        Invoke-Checked $python @('-B', 'gogrepoc.py', '--version')
    } finally {
        Pop-Location
    }

    $zipParent = Split-Path $zip -Parent
    New-Item -ItemType Directory -Path $zipParent -Force | Out-Null
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
    $temporaryZip = Join-Path $zipParent ("goglibraryapp-" + [Guid]::NewGuid() + ".zip")
    try {
        $archive = [IO.Compression.ZipFile]::Open($temporaryZip, [IO.Compression.ZipArchiveMode]::Create)
        try {
            foreach ($file in Get-ChildItem -LiteralPath $app -Recurse -File -Force) {
                $entry = 'GogLibraryApp/' + $file.FullName.Substring($app.Length + 1).Replace('\', '/')
                [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $file.FullName, $entry, [IO.Compression.CompressionLevel]::Optimal) | Out-Null
            }
        } finally {
            $archive.Dispose()
        }
        $archive = [IO.Compression.ZipFile]::OpenRead($temporaryZip)
        try {
            foreach ($entry in @('GogLibraryApp/GogLibraryApp.exe', 'GogLibraryApp/.goglibraryapp-runtime/pythonw.exe', 'GogLibraryApp/assets/index.html', 'GogLibraryApp/assets/goglibraryapp.ico', 'GogLibraryApp/gogrepoc.py')) {
                if (-not $archive.GetEntry($entry)) { throw "Missing archive entry: $entry" }
            }
        } finally {
            $archive.Dispose()
        }
        Move-Item -LiteralPath $temporaryZip -Destination $zip -Force
    } finally {
        Remove-Item -LiteralPath $temporaryZip -Force -ErrorAction SilentlyContinue
    }
} finally {
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
}
