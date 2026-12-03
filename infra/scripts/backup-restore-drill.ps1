<#
.SYNOPSIS
Reproducible PostgreSQL 16 backup -> checksum -> isolated scratch restore -> parity verify -> cleanup drill.
Supports both Azure Database for PostgreSQL (`-DbHost` + TLS) and local Docker PostgreSQL containers.
#>
param(
    [string]$DbHost = "127.0.0.1",
    [int]$DbPort = 5432,
    [string]$DbUser = "crm_admin",
    [string]$DbPassword = $env:DB_PASSWORD,
    [string]$SslMode = "prefer",
    [string]$SourceDatabase = "crm_db",
    [string]$DockerContainer = "",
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
$dumpFile = Join-Path $ArtifactDir "${SourceDatabase}_${timestamp}.dump"

$nativePgDump = Get-Command pg_dump -ErrorAction SilentlyContinue
$nativePgRestore = Get-Command pg_restore -ErrorAction SilentlyContinue
$nativePsql = Get-Command psql -ErrorAction SilentlyContinue

function Invoke-PgSql([string]$sql, [string]$targetDb = "postgres") {
    $env:PGPASSWORD = $DbPassword
    $env:PGSSLMODE = $SslMode
    if (-not $DockerContainer -and $nativePsql) {
        $sql | & psql --host=$DbHost --port=$DbPort --username=$DbUser --dbname=$targetDb -v ON_ERROR_STOP=1 -t -A
    } else {
        $container = if ($DockerContainer) { $DockerContainer } else { "crm-pg16-test" }
        $sql | & docker exec -i -e "PGPASSWORD=$DbPassword" $container psql -U $DbUser -d $targetDb -v ON_ERROR_STOP=1 -t -A
    }
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL execution failed ($LASTEXITCODE)" }
}

Write-Host "[1/5] Dumping PostgreSQL database '$SourceDatabase'..."
$env:PGPASSWORD = $DbPassword
$env:PGSSLMODE = $SslMode
if (-not $DockerContainer -and $nativePgDump -and $nativePgRestore -and $nativePsql) {
    & pg_dump --host=$DbHost --port=$DbPort --username=$DbUser --format=custom --no-owner --no-acl --file=$dumpFile $SourceDatabase
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }
} else {
    $container = if ($DockerContainer) { $DockerContainer } else { "crm-pg16-test" }
    & docker exec -e "PGPASSWORD=$DbPassword" $container pg_dump -U $DbUser -Fc --no-owner --no-acl -f "/tmp/crm_drill.dump" $SourceDatabase
    if ($LASTEXITCODE -ne 0) { throw "Docker pg_dump failed with exit code $LASTEXITCODE" }
    & docker cp "${container}:/tmp/crm_drill.dump" $dumpFile
    & docker exec $container rm -f /tmp/crm_drill.dump | Out-Null
}

$hash = (Get-FileHash -Path $dumpFile -Algorithm SHA256).Hash
$sizeBytes = (Get-Item $dumpFile).Length
Write-Host "[2/5] Dump created: $dumpFile ($sizeBytes bytes, SHA256=$hash)"

try {
    Write-Host "[3/5] Restoring dump into isolated scratch database '$ScratchDatabase'..."
    Invoke-PgSql "DROP DATABASE IF EXISTS $ScratchDatabase; CREATE DATABASE $ScratchDatabase;"
    if (-not $DockerContainer -and $nativePgRestore) {
        & pg_restore --host=$DbHost --port=$DbPort --username=$DbUser --dbname=$ScratchDatabase --no-owner --no-acl --single-transaction $dumpFile
        if ($LASTEXITCODE -ne 0) { throw "pg_restore into '$ScratchDatabase' failed ($LASTEXITCODE)." }
    } else {
        $container = if ($DockerContainer) { $DockerContainer } else { "crm-pg16-test" }
        & docker cp $dumpFile "${container}:/tmp/crm_drill_restore.dump"
        & docker exec -e "PGPASSWORD=$DbPassword" $container pg_restore -U $DbUser -d $ScratchDatabase --no-owner --no-acl --single-transaction /tmp/crm_drill_restore.dump
        $restoreCode = $LASTEXITCODE
        & docker exec $container rm -f /tmp/crm_drill_restore.dump | Out-Null
        if ($restoreCode -ne 0) { throw "Docker pg_restore into '$ScratchDatabase' failed ($restoreCode)." }
    }

    Write-Host "[4/5] Verifying table count, reporting views & company row parity..."
    $srcTables = [int]((Invoke-PgSql "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';" $SourceDatabase).Trim())
    $dstTables = [int]((Invoke-PgSql "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';" $ScratchDatabase).Trim())
    $srcViews = [int]((Invoke-PgSql "SELECT COUNT(*) FROM information_schema.views WHERE table_schema='public';" $SourceDatabase).Trim())
    $dstViews = [int]((Invoke-PgSql "SELECT COUNT(*) FROM information_schema.views WHERE table_schema='public';" $ScratchDatabase).Trim())
    $srcCompanies = [int]((Invoke-PgSql "SELECT COUNT(*) FROM companies;" $SourceDatabase).Trim())
    $dstCompanies = [int]((Invoke-PgSql "SELECT COUNT(*) FROM companies;" $ScratchDatabase).Trim())

    Write-Host "  Tables parity: source=$srcTables, restored=$dstTables"
    Write-Host "  Views parity: source=$srcViews, restored=$dstViews"
    Write-Host "  Companies row parity: source=$srcCompanies, restored=$dstCompanies"
    if ($srcTables -ne $dstTables -or $srcViews -ne $dstViews -or $srcCompanies -ne $dstCompanies) {
        throw "PostgreSQL backup/restore parity verification failed!"
    }
}
finally {
    Write-Host "[5/5] Dropping temporary scratch database '$ScratchDatabase'..."
    try {
        Invoke-PgSql "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$ScratchDatabase' AND pid <> pg_backend_pid();" "postgres" | Out-Null
        Invoke-PgSql "DROP DATABASE IF EXISTS $ScratchDatabase;" "postgres" | Out-Null
    } catch {
        Write-Warning "Cleanup warning: $_"
    }
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:PGSSLMODE -ErrorAction SilentlyContinue
    if (-not $KeepArtifacts) {
        Remove-Item -Recurse -Force -Path $ArtifactDir -ErrorAction SilentlyContinue
    }
}

Write-Host "POSTGRESQL BACKUP & RESTORE DRILL PASSED cleanly (SHA256=$hash)."
