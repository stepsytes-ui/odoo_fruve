param(
    [string]$EnvFile = (Join-Path $PSScriptRoot ".env.backup"),
    [string]$OdooUrl,
    [string]$DbName,
    [string]$MasterPwd,
    [string]$BackupDir,
    [int]$RetentionDays = 15
)

$ErrorActionPreference = "Stop"

# Cargar configuracion desde .env.backup si existe y no se pasaron parametros
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $val = $parts[1].Trim()
            switch ($key) {
                "ODOO_URL"       { if (-not $OdooUrl)   { $OdooUrl = $val } }
                "DB_NAME"        { if (-not $DbName)    { $DbName = $val } }
                "MASTER_PWD"     { if (-not $MasterPwd) { $MasterPwd = $val } }
                "BACKUP_DIR"     { if (-not $BackupDir) { $BackupDir = $val } }
                "RETENTION_DAYS" { if ($val -as [int])  { $RetentionDays = [int]$val } }
            }
        }
    }
}

if (-not $OdooUrl)   { $OdooUrl = "http://localhost:8069" }
if (-not $DbName)    { $DbName = "odoo18Pro" }
if (-not $BackupDir) { throw "Falta BACKUP_DIR." }
if (-not $MasterPwd) { throw "Falta MASTER_PWD (en .env.backup o parametro -MasterPwd)." }

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$logFile = Join-Path $BackupDir "backup.log"
function Write-Log([string]$Message) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$ts | $Message" | Out-File -FilePath $logFile -Append -Encoding UTF8
}

$stamp = Get-Date -Format "yyyy-MM-dd_HH-mm-ss"
$finalZip = Join-Path $BackupDir "${DbName}_${stamp}.zip"
$tmpZip   = "$finalZip.tmp"

Write-Log "Iniciando backup completo de '$DbName' desde $OdooUrl ..."

try {
    $endpoint = "$($OdooUrl.TrimEnd('/'))/web/database/backup"

    # curl.exe transmite directo a disco sin saturar RAM y soporta archivos > 2GB
    $meta = & curl.exe -sS --max-time 3600 `
        -w "%{http_code}|%{content_type}" `
        -o $tmpZip `
        -X POST $endpoint `
        -F "master_pwd=$MasterPwd" `
        -F "name=$DbName" `
        -F "backup_format=zip"

    if ($LASTEXITCODE -ne 0) {
        throw "curl.exe fallo con codigo $LASTEXITCODE"
    }

    $metaParts = $meta -split "\|", 2
    $httpCode = $metaParts[0]
    $contentType = if ($metaParts.Count -gt 1) { $metaParts[1] } else { "" }

    if ($httpCode -ne "200") {
        throw "HTTP $httpCode recibido desde Odoo (Content-Type: $contentType)."
    }

    if ($contentType -match "text/html") {
        throw "Odoo devolvio HTML en lugar de ZIP (revisa Master Password o logs de Odoo)."
    }

    if (-not (Test-Path $tmpZip) -or (Get-Item $tmpZip).Length -lt 1024) {
        throw "El archivo generado esta vacio o es demasiado pequeno."
    }

    # Verificar que el ZIP tiene un directorio central valido (detecta descargas truncadas)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($tmpZip)
    $entryCount = $zip.Entries.Count
    $zip.Dispose()

    if ($entryCount -lt 1) {
        throw "El archivo ZIP no contiene entradas."
    }

    Move-Item -Path $tmpZip -Destination $finalZip -Force
    $sizeMB = [math]::Round((Get-Item $finalZip).Length / 1MB, 2)
    Write-Log "OK: $finalZip ($sizeMB MB, $entryCount archivos internos)."

    # Limpiar respaldos antiguos solo si el respaldo actual fue exitoso
    if ($RetentionDays -gt 0) {
        $cutoff = (Get-Date).AddDays(-$RetentionDays)
        Get-ChildItem -Path $BackupDir -Filter "${DbName}_*.zip" |
            Where-Object { $_.LastWriteTime -lt $cutoff } |
            ForEach-Object {
                Remove-Item $_.FullName -Force
                Write-Log "Eliminado respaldo antiguo: $($_.Name)"
            }
    }
}
catch {
    if (Test-Path $tmpZip) { Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue }
    Write-Log "ERROR: $($_.Exception.Message)"
    throw
}
