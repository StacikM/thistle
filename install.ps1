# Installs Thistle on Windows from PowerShell: clones the engine (there's no
# prebuilt package -- see docs/building.md) to a stable location, then puts a
# `thistle` command on your PATH. Same defaults and env var names as
# install.sh and install.bat.
#
# Usage:
#   irm https://raw.githubusercontent.com/StacikM/thistle/main/install.ps1 | iex
#   .\install.ps1                   # or run it locally from a clone
#
# Env overrides:
#   THISTLE_HOME     where the engine lives (default: $HOME\.thistle)
#   THISTLE_BIN_DIR  where the `thistle` command goes (default: $HOME\.local\bin)

# Everything is inside a script block and fails with `throw`, never `exit`:
# under `irm | iex` the script runs in the user's own session, and `exit`
# would close their terminal window.
& {
    $RepoUrl = 'https://github.com/StacikM/thistle.git'
    $UserHome = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
    $InstallDir = if ($env:THISTLE_HOME) { $env:THISTLE_HOME } else { Join-Path $UserHome '.thistle' }
    $BinDir = if ($env:THISTLE_BIN_DIR) { $env:THISTLE_BIN_DIR } else { Join-Path (Join-Path $UserHome '.local') 'bin' }
    $OnWindows = $env:OS -eq 'Windows_NT'

    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'thistle: git is required (used to fetch the engine source). Install it from https://git-scm.com or with: winget install Git.Git'
    }

    # `python` on a fresh Windows can be the Microsoft Store stub, which exists
    # on PATH but only opens the Store, so each candidate is actually run.
    $PythonCmd = $null
    foreach ($candidate in @(@('python'), @('py', '-3'), @('python3'))) {
        if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
        $exe = $candidate[0]
        $pre = @($candidate | Select-Object -Skip 1)
        try {
            & $exe @pre -c 'import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)' 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $PythonCmd = $candidate -join ' '; break }
        } catch { }
    }
    if (-not $PythonCmd) {
        throw 'thistle: Python 3 is required (the CLI is stdlib-only, but it does need an interpreter). Install it from https://python.org or with: winget install Python.Python.3.12'
    }

    if (Test-Path (Join-Path $InstallDir '.git')) {
        Write-Host "==> Updating existing install at $InstallDir"
        git -C $InstallDir pull --ff-only
        if ($LASTEXITCODE -ne 0) { throw "thistle: git pull failed in $InstallDir" }
    } else {
        Write-Host "==> Cloning Thistle to $InstallDir"
        git clone --depth 1 $RepoUrl $InstallDir
        if ($LASTEXITCODE -ne 0) { throw "thistle: git clone failed" }
    }

    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

    # A .bat wrapper, not a symlink: a symlink needs Developer Mode or an
    # elevated prompt. Same file install.bat writes, so either installer can
    # update an install made by the other.
    $CliPath = Join-Path (Join-Path (Join-Path $InstallDir 'tools') 'thistle-cli') 'thistle.py'
    $Wrapper = Join-Path $BinDir 'thistle.bat'
    Set-Content -Path $Wrapper -Encoding ASCII -Value "@echo off`r`n$PythonCmd `"$CliPath`" %*"

    Write-Host "==> Engine: $InstallDir"
    Write-Host "==> CLI:    $Wrapper"
    Write-Host ''

    $sep = [IO.Path]::PathSeparator
    $onPath = ($env:PATH -split [regex]::Escape($sep)) | Where-Object { $_.TrimEnd('\', '/') -ieq $BinDir.TrimEnd('\', '/') }
    if ($onPath) {
        Write-Host 'Try: thistle new mygame; cd mygame; thistle run'
        return
    }

    if (-not $OnWindows) {
        Write-Host "$BinDir isn't on your PATH yet. Add it to your shell profile, then open a new terminal."
        return
    }

    # Read and write the user PATH through the registry as the raw string:
    # [Environment]::GetEnvironmentVariable expands %VARS% in it, and writing
    # that back would replace the user's %USERPROFILE%-style entries for good.
    $key = Get-Item -Path 'HKCU:\Environment'
    $userPath = $key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    $entries = @($userPath -split ';' | Where-Object { $_ -ne '' })
    if (-not ($entries | Where-Object { $_.TrimEnd('\') -ieq $BinDir.TrimEnd('\') })) {
        $newPath = (@($entries) + $BinDir) -join ';'
        Set-ItemProperty -Path 'HKCU:\Environment' -Name 'Path' -Value $newPath -Type ExpandString

        # Tell Explorer the environment changed, so terminals opened from now
        # on see the new PATH without signing out.
        if (-not ('Thistle.EnvBroadcast' -as [type])) {
            Add-Type -Namespace Thistle -Name EnvBroadcast -MemberDefinition @'
[DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Auto)]
public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam, uint fuFlags, uint uTimeout, out UIntPtr lpdwResult);
'@
        }
        $result = [UIntPtr]::Zero
        [Thistle.EnvBroadcast]::SendMessageTimeout([IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, 'Environment', 2, 5000, [ref]$result) | Out-Null
        Write-Host "==> Added $BinDir to your PATH"
    }
    $env:PATH = "$env:PATH;$BinDir"
    Write-Host 'Try (here, or in a new terminal): thistle new mygame; cd mygame; thistle run'
}
