CREATE VIEW dbo.UITMCommission1 AS
WITH receipts AS (
 SELECT a.SourceKey AS InvoiceKey,ad.SourceDtlKey AS LineKey,p.DocDate AS PaidOn,
        kd.AutoKey AS Allocation,kd.LocalInvoiceAmt AS Applied,ad.LocalNetAmount AS ARNet,
        p.DebtorCode AS Payer,a.DocNo AS InvoiceNo,k.DiscountAmt AS Discount
 FROM dbo.ARPayment p
 JOIN dbo.ARPaymentKnockOff k ON k.DocKey=p.DocKey AND k.KnockOffDocType='RI'
 JOIN dbo.ARPaymentKnockOffDetail kd ON kd.KnockOffKey=k.KnockOffKey
 JOIN dbo.ARInvoice a ON a.DocKey=k.KnockOffDocKey AND a.SourceType='IV' AND a.Cancelled='F'
 JOIN dbo.ARInvoiceDTL ad ON ad.DocKey=a.DocKey AND ad.DtlKey=kd.KnockOffDtlKey
 WHERE p.Cancelled='F' AND p.DocStatus='A' AND p.DocDate<=GETDATE()
), credits AS (
 SELECT a.SourceKey AS InvoiceKey,MIN(c.DocDate) AS CreditDate
 FROM dbo.ARCN c
 JOIN dbo.ARCNKnockOff k ON c.DocKey=k.DocKey AND k.KnockOffDocType='RI'
 JOIN dbo.ARInvoice a ON a.DocKey=k.KnockOffDocKey AND a.SourceType='IV'
 WHERE c.Cancelled='F' AND c.DocDate<=GETDATE()
 GROUP BY a.SourceKey
)
SELECT i.DocNo,i.DocDate,i.DebtorCode,i.SalesAgent,d.DtlKey,d.ItemCode,t.ItemBrand,
 d.UOM,d.Qty,d.LocalSubTotalExTax,d.LocalTotalCost,r.PaidOn,r.Allocation,r.Applied,c.CreditDate,
 CASE WHEN r.Allocation IS NOT NULL AND
 (r.Payer<>i.DebtorCode OR r.InvoiceNo<>i.DocNo OR r.ARNet IS NULL
 OR ABS(r.ARNet-d.LocalSubTotalExTax)>=0.01 OR COALESCE(r.Discount,0)<>0)
 THEN 1 ELSE 0 END AS CheckLink
FROM dbo.IV i JOIN dbo.IVDTL d ON d.DocKey=i.DocKey
LEFT JOIN dbo.Item t ON t.ItemCode=d.ItemCode
LEFT JOIN receipts r ON r.InvoiceKey=i.DocKey AND r.LineKey=d.DtlKey
LEFT JOIN credits c ON c.InvoiceKey=i.DocKey
WHERE i.Cancelled='F' AND i.DocStatus='A' AND i.DocDate>='20260101'
 AND i.DocDate<=GETDATE() AND d.LocalSubTotalExTax>0
