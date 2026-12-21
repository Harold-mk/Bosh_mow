# Shortcuts to the built app, for this user: "Bosh mow" in the Start menu and on the
# Desktop, which open dist\Bosh mow\Bosh mow.exe. Run it once the app is built
# (pyinstaller bosh_mow.spec), from the root of the repository:
#     .\shortcuts.ps1
# A build again keeps them working. They are removed like any other shortcut.

$exe = Join-Path $PSScriptRoot "dist\Bosh mow\Bosh mow.exe"
if (-not (Test-Path $exe)) {
    throw "dist\Bosh mow\Bosh mow.exe is missing: build the app first (pyinstaller bosh_mow.spec)."
}

$shell = New-Object -ComObject WScript.Shell
foreach ($folder in [Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop")) {
    $shortcut = $shell.CreateShortcut((Join-Path $folder "Bosh mow.lnk"))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = Split-Path $exe
    $shortcut.IconLocation = "$exe,0"
    $shortcut.Description = "Apprendre ses cours"
    $shortcut.Save()
    $shortcut.FullName
}
