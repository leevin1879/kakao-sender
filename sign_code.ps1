param(
    [Parameter(Mandatory = $true)]
    [string]$FilePath
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $FilePath)) {
    Write-Host "[CodeSign] File not found: $FilePath" -ForegroundColor Yellow
    exit 0
}

$ResolvedFile = (Resolve-Path -LiteralPath $FilePath).Path
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# Load optional .env.codesign if present
$EnvFile = Join-Path $ScriptDir ".env.codesign"
if (Test-Path -LiteralPath $EnvFile) {
    Get-Content -LiteralPath $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $val = $parts[1].Trim().Trim('"').Trim("'")
            [System.Environment]::SetEnvironmentVariable($key, $val, "Process")
        }
    }
}

$PfxPath = $env:CODESIGN_PFX_PATH
if (-not $PfxPath) {
    $DefaultPfx = Join-Path $ScriptDir "certs\codesign.pfx"
    if (Test-Path -LiteralPath $DefaultPfx) {
        $PfxPath = $DefaultPfx
    }
}
$PfxPassword = $env:CODESIGN_PFX_PASSWORD
$CertThumbprint = $env:CODESIGN_THUMBPRINT
$CertSubject = $env:CODESIGN_SUBJECT
$TimestampUrl = if ($env:CODESIGN_TIMESTAMP_URL) { $env:CODESIGN_TIMESTAMP_URL } else { "http://timestamp.digicert.com" }

# Locate signtool.exe if installed (Windows SDK)
function Find-SignTool {
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $sdkRoots = @(
        "C:\Program Files (x86)\Windows Kits\10\bin",
        "C:\Program Files\Windows Kits\10\bin"
    )
    foreach ($root in $sdkRoots) {
        if (Test-Path -LiteralPath $root) {
            $found = Get-ChildItem -LiteralPath $root -Recurse -Filter "signtool.exe" -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match "x64" } |
                Sort-Object FullName -Descending |
                Select-Object -First 1
            if ($found) { return $found.FullName }
        }
    }
    return $null
}

$SignTool = Find-SignTool

# 1. Try signing with PFX file
if ($PfxPath -and (Test-Path -LiteralPath $PfxPath)) {
    Write-Host "[CodeSign] Signing $ResolvedFile using PFX: $PfxPath" -ForegroundColor Cyan
    if ($SignTool) {
        $argsList = @("sign", "/fd", "SHA256", "/tr", $TimestampUrl, "/td", "SHA256", "/f", $PfxPath)
        if ($PfxPassword) {
            $argsList += @("/p", $PfxPassword)
        }
        $argsList += $ResolvedFile
        & $SignTool @argsList
        if ($LASTEXITCODE -ne 0) {
            throw "[CodeSign] signtool.exe failed with exit code $LASTEXITCODE"
        }
        Write-Host "[CodeSign] Successfully signed (signtool PFX): $ResolvedFile" -ForegroundColor Green
        exit 0
    } else {
        $flags = [System.Security.Cryptography.X509Certificates.X509KeyStorageFlags]::Exportable
        $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($PfxPath, $PfxPassword, $flags)
        $res = Set-AuthenticodeSignature -FilePath $ResolvedFile -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -IncludeChain All
        if ($res.Status -ne "Valid" -and $res.Status -ne "UnknownError") {
            Write-Host "[CodeSign] Set-AuthenticodeSignature status: $($res.Status) - $($res.StatusMessage)" -ForegroundColor Yellow
        } else {
            Write-Host "[CodeSign] Successfully signed (Authenticode PFX): $ResolvedFile ($($res.Status))" -ForegroundColor Green
        }
        exit 0
    }
}

# 2. Try signing with Certificate from Windows Store / Hardware USB Token (EV/OV)
$StoreCert = $null
if ($CertThumbprint) {
    $cleanThumb = ($CertThumbprint -replace "\s+", "").ToUpper()
    $StoreCert = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My -ErrorAction SilentlyContinue |
        Where-Object { $_.Thumbprint -eq $cleanThumb } |
        Select-Object -First 1
} elseif ($CertSubject) {
    $StoreCert = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My -CodeSigningCert -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -like "*$CertSubject*" -and $_.NotAfter -gt (Get-Date) } |
        Sort-Object NotAfter -Descending |
        Select-Object -First 1
} else {
    # Auto-detect valid public Code Signing cert in Windows Store
    $StoreCert = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My -CodeSigningCert -ErrorAction SilentlyContinue |
        Where-Object { $_.NotAfter -gt (Get-Date) -and $_.Issuer -ne $_.Subject } |
        Sort-Object NotAfter -Descending |
        Select-Object -First 1
}

if ($StoreCert) {
    Write-Host "[CodeSign] Signing $ResolvedFile using Windows Store Certificate: $($StoreCert.Subject) [$($StoreCert.Thumbprint)]" -ForegroundColor Cyan
    if ($SignTool) {
        & $SignTool sign /fd SHA256 /tr $TimestampUrl /td SHA256 /sha1 $StoreCert.Thumbprint $ResolvedFile
        if ($LASTEXITCODE -ne 0) {
            throw "[CodeSign] signtool.exe failed with exit code $LASTEXITCODE"
        }
        Write-Host "[CodeSign] Successfully signed (signtool Store/Token): $ResolvedFile" -ForegroundColor Green
        exit 0
    } else {
        $res = Set-AuthenticodeSignature -FilePath $ResolvedFile -Certificate $StoreCert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -IncludeChain All
        Write-Host "[CodeSign] Signed (Authenticode Store): $ResolvedFile ($($res.Status))" -ForegroundColor Green
        exit 0
    }
}

Write-Host "[CodeSign] No Code Signing Certificate found (certs\codesign.pfx or Windows Certificate Store). Skipping signature for $(Split-Path -Leaf $ResolvedFile)." -ForegroundColor DarkGray
exit 0
