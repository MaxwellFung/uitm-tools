# Read-only AutoCount schema audit. No invoice, payment or customer rows.
$ErrorActionPreference = 'Stop'
$db = New-Object System.Data.SqlClient.SqlConnection
$db.ConnectionString = 'Server=lpc:.\A2006;Database=AED_UITSB;Integrated Security=True;Connect Timeout=6;'
try {
    $db.Open()
    $query = $db.CreateCommand()
    $query.CommandTimeout = 15
    $query.CommandText = @'
SELECT TABLE_NAME, COLUMN_NAME
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA='dbo'
AND (TABLE_NAME IN ('IV','IVDTL','ARInvoice','ARInvoiceDtl','Item','ItemUOM','StockDTL','SalesAgent','CN','CNDTL')
     OR TABLE_NAME LIKE 'ARPayment%' OR TABLE_NAME LIKE 'ARCN%'
     OR TABLE_NAME LIKE 'AR%KnockOff%' OR TABLE_NAME LIKE 'AR%CreditNote%')
AND (COLUMN_NAME LIKE '%Key%' OR COLUMN_NAME LIKE '%Qty%' OR COLUMN_NAME LIKE '%Cost%'
     OR COLUMN_NAME LIKE '%Date%' OR COLUMN_NAME LIKE '%Amt%' OR COLUMN_NAME LIKE '%Amount%'
     OR COLUMN_NAME LIKE '%Total%' OR COLUMN_NAME LIKE '%Rate%' OR COLUMN_NAME LIKE '%Agent%'
     OR COLUMN_NAME LIKE '%Doc%' OR COLUMN_NAME LIKE '%Tax%' OR COLUMN_NAME LIKE '%Source%'
     OR COLUMN_NAME IN ('Cancelled','DebtorCode','ItemCode','UOM','BaseUOM','ItemGroup','ItemBrand',
        'ItemType','ItemCategory','CurrencyCode','Seq','KnockOff','AccNo','UnitPrice','PaymentMethod'))
ORDER BY TABLE_NAME,ORDINAL_POSITION
'@
    $table = New-Object System.Data.DataTable
    $table.Load($query.ExecuteReader())
    $table | Group-Object TABLE_NAME | ForEach-Object {
        Write-Output ($_.Name + ' = ' + ($_.Group.COLUMN_NAME -join ', '))
    }
} finally {
    $db.Dispose()
}
