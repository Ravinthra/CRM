<#
.SYNOPSIS
Reproducible MySQL 8 backup -> checksum -> isolated scratch restore -> verify -> cleanup drill.
Supports both local `mysqldump`/`mysql` binaries and Docker MySQL container (`crm-mysql-1`).
#>
param(
    [string]$DbHost = "127.0.0.1",
    [int]$DbPort = 3307,
    [string]$DbUser = "root",
    [string]$DbPassword = $env:DB_PASSWORD,
    [string]$SourceDatabase = "crm_db",
    [string]$DockerContainer = "crm-mysql-1",
    [string]$ScratchDatabase = "crm_backup_drill_tmp",
    [string]$ArtifactDir = "d:\Rv\IQ\CRM\backend\tmp_backup_drill",
    [switch]$KeepArtifacts
)

$ErrorActionPreference = "Stop"
if (-not $DbPassword) {
    throw "Pass -DbPassword or set DB_PASSWORD environment variable before running backup drill."
}

New-Item -ItemType Directory -Force -Path $ArtifactDir | Out-Null
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$dumpFile = Join-Path $ArtifactDir "${SourceDatabase}_${timestamp}.sql"

$nativeMysqldump = Get-Command mysqldump -ErrorAction SilentlyContinue
$nativeMysql = Get-Command mysql -ErrorAction SilentlyContinue

Write-Host "[1/5] Dumping MySQL database '$SourceDatabase'..."
if ($nativeMysqldump -and $nativeMysql -and -not $DockerContainer) {
    $env:MYSQL_PWD = $DbPassword
    & mysqldump --host=$DbHost --port=$DbPort --user=$DbUser --single-transaction --routines --triggers --set-gtid-purged=OFF $SourceDatabase | Out-File -FilePath $dumpFile -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "mysqldump failed with exit code $LASTEXITCODE" }
} else {
    $env:MYSQL_PWD = $DbPassword
    docker exec -e "MYSQL_PWD=$DbPassword" $DockerContainer mysqldump -u $DbUser --single-transaction --routines --triggers --set-gtid-purged=OFF $SourceDatabase | Out-File -FilePath $dumpFile -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "Docker mysqldump failed with exit code $LASTEXITCODE" }
}

$hash = (Get-FileHash -Path $dumpFile -Algorithm SHA256).Hash
$sizeBytes = (Get-Item $dumpFile).Length
Write-Host "[2/5] Dump created: $dumpFile ($sizeBytes bytes, SHA256=$hash)"

function Invoke-MysqlSql([string]$sql, [string]$targetDb = "") {
    if ($nativeMysql -and -not $DockerContainer) {
        $env:MYSQL_PWD = $DbPassword
        $argsList = @("--host=$DbHost", "--port=$DbPort", "--user=$DbUser", "-N", "-B")
        if ($targetDb) { $argsList += $targetDb }
        $sql | & mysql @argsList
    } else {
        $argsList = @("exec", "-i", "-e", "MYSQL_PWD=$DbPassword", $DockerContainer, "mysql", "-u", $DbUser, "-N", "-B")
        if ($targetDb) { $argsList += $targetDb }
        $sql | & docker @argsList
    }
    if ($LASTEXITCODE -ne 0) { throw "MySQL execution failed ($LASTEXITCODE)" }
}

try {
    Write-Host "[3/5] Restoring dump into isolated scratch schema '$ScratchDatabase'..."
    Invoke-MysqlSql "DROP DATABASE IF EXISTS $ScratchDatabase; CREATE DATABASE $ScratchDatabase CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
    $dumpContent = Get-Content -Raw -Path $dumpFile
    if ($nativeMysql -and -not $DockerContainer) {
        $env:MYSQL_PWD = $DbPassword
        $dumpContent | & mysql --host=$DbHost --port=$DbPort --user=$DbUser $ScratchDatabase
    } else {
        $dumpContent | & docker exec -i -e "MYSQL_PWD=$DbPassword" $DockerContainer mysql -u $DbUser $ScratchDatabase
    }
    if ($LASTEXITCODE -ne 0) { throw "Restore into '$ScratchDatabase' failed." }

    Write-Host "[4/5] Verifying table count & sample row parity..."
    $srcTables = [int](Invoke-MysqlSql "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='$SourceDatabase' AND TABLE_TYPE='BASE TABLE';")
    $dstTables = [int](Invoke-MysqlSql "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='$ScratchDatabase' AND TABLE_TYPE='BASE TABLE';")
    $srcCompanies = [int](Invoke-MysqlSql "SELECT COUNT(*) FROM companies;" $SourceDatabase)
    $dstCompanies = [int](Invoke-MysqlSql "SELECT COUNT(*) FROM companies;" $ScratchDatabase)

    Write-Host "  Tables parity: source=$srcTables, restored=$dstTables"
    Write-Host "  Companies row parity: source=$srcCompanies, restored=$dstCompanies"
    if ($srcTables -ne $dstTables -or $srcCompanies -ne $dstCompanies) {
        throw "Backup/restore parity verification failed!"
    }
}
finally {
    Write-Host "[5/5] Dropping temporary scratch database '$ScratchDatabase'..."
    try {
        Invoke-MysqlSql "DROP DATABASE IF EXISTS $ScratchDatabase;"
    } catch {
        Write-Warning "Cleanup warning: $_"
    }
    Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue
    if (-not $KeepArtifacts) {
        Remove-Item -Recurse -Force -Path $ArtifactDir -ErrorAction SilentlyContinue
    }
}

Write-Host "BACKUP & RESTORE DRILL PASSED cleanly (SHA256=$hash)."
