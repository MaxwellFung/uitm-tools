# Run locally on the SQL server. Use a reviewed set of private purchase/sales pairs.
& {
$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ne 'DB-SERVER') { throw 'Run on DB-SERVER.' }
$views = @'
-- PLANNING_SQL
'@
if ($views.Contains('-- PLANNING_SQL')) { throw 'Use the generated setup from prepare_planning.py.' }
$db = New-Object System.Data.SqlClient.SqlConnection
$db.ConnectionString='Server=lpc:.\A2006;Database=AED_UITSB;Integrated Security=True;Connect Timeout=8;'
try {
    $db.Open()
    $tx = $db.BeginTransaction()
    $cmd = $db.CreateCommand()
    $cmd.Transaction = $tx
    $cmd.CommandTimeout = 45
    try {
        $cmd.CommandText = @'
SET XACT_ABORT ON;
SET LOCK_TIMEOUT 5000;
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name=N'DB-SERVER\readonly' AND type='U' AND sid=SUSER_SID(N'DB-SERVER\readonly'))
    THROW 51000,'Missing dedicated reader',1;
'@
        [void]$cmd.ExecuteNonQuery()
        $created = 0
        foreach ($sql in ($views -split '(?m)^GO\s*$')) {
            $definition = $sql.Trim()
            if ($definition -notmatch '^CREATE VIEW dbo\.(UITMPlan(?:Products|Orders|Map|Demand)1) AS') {throw 'Unexpected reporting view.'}
            $name = $Matches[1]
            $cmd.CommandText = "SELECT OBJECT_DEFINITION(OBJECT_ID('dbo.$name','V'))"
            $prior = $cmd.ExecuteScalar()
            if ($prior -is [DBNull]) {
                $cmd.CommandText = $definition
                [void]$cmd.ExecuteNonQuery()
                $created++
            } elseif (($prior.Trim() -replace '\r','') -cne ($definition -replace '\r','')) {
                throw "Existing view dbo.$name differs. No objects replaced."
            }
            $cmd.CommandText = "GRANT SELECT ON OBJECT::dbo.$name TO [DB-SERVER\readonly]"
            [void]$cmd.ExecuteNonQuery()
        }
        $cmd.CommandText = @'
EXECUTE AS USER=N'DB-SERVER\readonly';
IF (SELECT COUNT(*) FROM dbo.UITMPlanMap1)<>3 OR EXISTS (
   SELECT 1 FROM dbo.UITMPlanMap1 m
   LEFT JOIN dbo.UITMPlanProducts1 a ON a.ItemCode=m.PurchaseCode
   LEFT JOIN dbo.UITMPlanProducts1 b ON b.ItemCode=m.SalesCode
   WHERE ISNULL(a.BaseUOM,'')<>'VIAL' OR ISNULL(b.BaseUOM,'')<>'VIAL'
   OR ISNULL(a.BaseRate,0)<>1 OR ISNULL(b.BaseRate,0)<>1
   OR a.supplier IS NULL OR b.supplier IS NULL OR a.supplier<>b.supplier
) THROW 51001,'Verify mapped supplier names, units and item codes',1;
SELECT COUNT_BIG(*) FROM dbo.UITMPlanOrders1;
SELECT COUNT_BIG(*) FROM dbo.UITMPlanDemand1;
REVERT;
'@
        $rows = $cmd.ExecuteScalar()
        $tx.Commit()
        Write-Host "PASS - $created new reporting views. Reader verified. $rows order groups." -ForegroundColor Green
        Write-Host 'After deployment, refresh the website and sign in again.'
    } catch {
        if ($tx.Connection) { $tx.Rollback() }
        throw
    }
} finally { $db.Dispose() }
}
