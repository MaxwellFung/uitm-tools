# One-time reporting upgrade. Run on DB-SERVER with the existing SQL administrator.
param([Parameter(Mandatory)][string]$Customer,[Parameter(Mandatory)][string]$Name,
      [Parameter(Mandatory)][ValidateRange(0.000001,100)][decimal]$Increase)
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne 'DB-SERVER'){throw 'Run on DB-SERVER.'}
$private='C:\Program Files\UITM Uptime\private'
if(!(Test-Path -LiteralPath "$private\commission-policy.json")){throw 'Commission setup missing.'}
$settings=Join-Path $private 'commission-customers.json'
$json=ConvertTo-Json -InputObject @([ordered]@{customer=$Customer;name=$Name;percent=$Increase}) -Compress
if((Test-Path -LiteralPath $settings) -and [IO.File]::ReadAllText($settings).Trim() -cne $json){
    throw 'A different customer configuration already exists. It has been preserved.'
}
$definition=@'
CREATE VIEW dbo.UITMCommission2 AS
WITH receipts AS (
 SELECT kd.AutoKey AS Allocation,p.DocNo AS ReceiptNo
 FROM dbo.ARPayment p
 JOIN dbo.ARPaymentKnockOff k ON k.DocKey=p.DocKey AND k.KnockOffDocType='RI'
 JOIN dbo.ARPaymentKnockOffDetail kd ON kd.KnockOffKey=k.KnockOffKey
 WHERE p.Cancelled='F' AND p.DocStatus='A' AND p.DocDate<=GETDATE()
), creditLines AS (
 SELECT c.DocKey,c.DocNo,c.DocDate,c.DebtorCode,c.SalesAgent,d.DtlKey,d.ItemCode,t.ItemBrand,
        ABS(d.LocalSubTotalExTax) AS Amount,i.DocNo AS Invoice,id.DtlKey AS InvoiceLine
 FROM dbo.CN c
 JOIN dbo.CNDTL d ON d.DocKey=c.DocKey
 LEFT JOIN dbo.Item t ON t.ItemCode=d.ItemCode
 LEFT JOIN dbo.IV i ON d.FromDocType='IV' AND i.DocNo=d.FromDocNo AND i.DebtorCode=c.DebtorCode
       AND i.Cancelled='F' AND i.DocStatus='A' AND i.DocDate>='20260101' AND i.DocDate<=c.DocDate
 LEFT JOIN dbo.IVDTL id ON id.DocKey=i.DocKey AND id.DtlKey=d.FromDocDtlKey AND id.ItemCode=d.ItemCode
 WHERE c.Cancelled='F' AND c.DocStatus='A' AND c.DocDate>='20260101' AND c.DocDate<=GETDATE()
       AND d.LocalSubTotalExTax<>0
), creditTotals AS (
 SELECT DocKey,SUM(Amount) AS Amount,COUNT(*)-COUNT(InvoiceLine) AS MissingLinks
 FROM creditLines GROUP BY DocKey
), allocations AS (
 SELECT c.SourceKey AS CreditKey,n.DocNo,n.DocDate,c.DebtorCode,kd.AutoKey,kd.LocalInvoiceAmt AS Amount,
        a.DocNo AS Invoice,ad.SourceDtlKey AS InvoiceLine,
        CASE WHEN a.DocKey IS NULL OR ad.DtlKey IS NULL OR ad.SourceDtlKey IS NULL OR a.DebtorCode<>c.DebtorCode
             OR i.DocKey IS NULL OR id.DtlKey IS NULL OR ad.LocalNetAmount IS NULL
             OR ABS(ad.LocalNetAmount-id.LocalSubTotalExTax)>=0.01 OR kd.LocalInvoiceAmt<=0
             OR kd.LocalInvoiceAmt IS NULL THEN 1 ELSE 0 END AS Bad
 FROM dbo.ARCN c
 JOIN dbo.CN n ON n.DocKey=c.SourceKey AND n.DebtorCode=c.DebtorCode
 JOIN dbo.ARCNKnockOff k ON k.DocKey=c.DocKey AND k.KnockOffDocType='RI'
 JOIN dbo.ARCNKnockOffDetail kd ON kd.KnockOffKey=k.KnockOffKey
 LEFT JOIN dbo.ARInvoice a ON a.DocKey=k.KnockOffDocKey AND a.SourceType='IV' AND a.Cancelled='F'
 LEFT JOIN dbo.ARInvoiceDTL ad ON ad.DocKey=a.DocKey AND ad.DtlKey=kd.KnockOffDtlKey
 LEFT JOIN dbo.IV i ON i.DocKey=a.SourceKey AND i.DocNo=a.DocNo AND i.DebtorCode=c.DebtorCode
       AND i.Cancelled='F' AND i.DocStatus='A' AND i.DocDate>='20260101' AND i.DocDate<=n.DocDate
 LEFT JOIN dbo.IVDTL id ON id.DocKey=i.DocKey AND id.DtlKey=ad.SourceDtlKey AND id.LocalSubTotalExTax>0
 WHERE c.SourceType='CN' AND c.Cancelled='F' AND c.DocStatus='A' AND c.DocDate<=GETDATE()
), usableAllocations AS (
 SELECT a.CreditKey FROM allocations a
 JOIN creditTotals t ON t.DocKey=a.CreditKey AND t.MissingLinks>0
 GROUP BY a.CreditKey
 HAVING MAX(a.Bad)=0 AND ABS(SUM(a.Amount)-MAX(t.Amount))<0.01
)
SELECT v.DocNo,v.DocDate,v.DebtorCode,v.SalesAgent,v.DtlKey,v.ItemCode,v.ItemBrand,v.UOM,v.Qty,
       v.LocalSubTotalExTax,v.LocalTotalCost,v.PaidOn,v.Allocation,v.Applied,v.CreditDate,v.CheckLink,
       r.ReceiptNo AS ReferenceNo,'IV' AS RecordKind
FROM dbo.UITMCommission1 v LEFT JOIN receipts r ON r.Allocation=v.Allocation
UNION ALL
SELECT a.Invoice,a.DocDate,a.DebtorCode,NULL,a.InvoiceLine,NULL,NULL,NULL,NULL,
       NULL,NULL,NULL,a.AutoKey,a.Amount,a.DocDate,0,a.DocNo,'AR'
FROM allocations a JOIN usableAllocations u ON u.CreditKey=a.CreditKey
UNION ALL
SELECT c.Invoice,c.DocDate,c.DebtorCode,c.SalesAgent,c.InvoiceLine,c.ItemCode,c.ItemBrand,NULL,NULL,
       NULL,NULL,NULL,c.DtlKey,c.Amount,c.DocDate,0,c.DocNo,'CN'
FROM creditLines c LEFT JOIN usableAllocations u ON u.CreditKey=c.DocKey
WHERE u.CreditKey IS NULL
'@
$db=New-Object System.Data.SqlClient.SqlConnection
$db.ConnectionString='Server=lpc:.\A2006;Database=AED_UITSB;Integrated Security=True;Connect Timeout=8;'
try {
    $db.Open()
    $tx=$db.BeginTransaction()
    $cmd=$db.CreateCommand()
    $cmd.Transaction=$tx
    $cmd.CommandTimeout=90
    $cmd.CommandText=@'
SET XACT_ABORT ON;
SET LOCK_TIMEOUT 5000;
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name=N'DB-SERVER\readonly' AND type='U' AND sid=SUSER_SID(N'DB-SERVER\readonly'))
 THROW 51000,'Missing dedicated reader',1;
SELECT OBJECT_DEFINITION(OBJECT_ID('dbo.UITMCommission2','V'))
'@
    $old=$cmd.ExecuteScalar()
    if($old -is [DBNull]){
        $cmd.CommandText=$definition
        [void]$cmd.ExecuteNonQuery()
    } elseif (($old.Trim() -replace '\r','') -cne ($definition.Trim() -replace '\r','')) {
        throw 'Different commission view present. No replacement made.'
    }
    $cmd.CommandText=@'
GRANT SELECT ON OBJECT::dbo.UITMCommission2 TO [DB-SERVER\readonly];
EXECUTE AS USER=N'DB-SERVER\readonly';
SELECT COUNT_BIG(Allocation) AS Receipts,COUNT_BIG(DISTINCT Allocation) AS UniqueReceipts,
 COUNT_BIG(ReferenceNo) AS ReceiptRefs,COUNT_BIG(CASE WHEN DebtorCode=@code THEN 1 END) AS Matched
FROM dbo.UITMCommission2 WHERE RecordKind='IV';
SELECT COUNT_BIG(*) AS Credits,COUNT_BIG(CASE WHEN DtlKey IS NULL THEN 1 END) AS ToCheck
FROM dbo.UITMCommission2 WHERE RecordKind<>'IV';
REVERT;
'@
    [void]$cmd.Parameters.AddWithValue('@code',$Customer)
    $adapter=New-Object System.Data.SqlClient.SqlDataAdapter($cmd)
    $data=New-Object System.Data.DataSet
    [void]$adapter.Fill($data)
    $r=$data.Tables[0].Rows[0]
    $c=$data.Tables[1].Rows[0]
    if($r.Receipts -lt 1 -or $r.Receipts -ne $r.UniqueReceipts -or $r.Receipts -ne $r.ReceiptRefs){
        throw 'Missing or duplicate OR references. SQL changes rolled back.'
    }
    if($r.Matched -lt 1){throw 'Customer code not found on invoices. SQL changes rolled back.'}
    $tx.Commit()
    if(!(Test-Path -LiteralPath $settings)){
        $temp=Join-Path $private ([guid]::NewGuid().ToString()+'.tmp')
        try {
            [IO.File]::WriteAllText($temp,$json,[Text.UTF8Encoding]::new($false))
            [IO.File]::Move($temp,$settings)
        } finally {
            if(Test-Path -LiteralPath $temp){Remove-Item -LiteralPath $temp}
        }
    }
    Write-Host "PASS - $($r.ReceiptRefs) OR links, $($c.Credits) credit lines, $($c.ToCheck) without invoice line. $Name +$Increase%. Refresh Commission." -ForegroundColor Green
} finally {
    $db.Dispose()
}
