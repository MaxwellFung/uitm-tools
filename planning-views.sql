CREATE VIEW dbo.UITMPlanProducts1 AS
WITH history AS (
 SELECT d.ItemCode,h.CreditorCode,h.DocDate,d.DtlKey,h.CurrencyCode,d.UnitPrice,d.Rate,'PI' AS kind
 FROM dbo.PI h JOIN dbo.PIDTL d ON h.DocKey=d.DocKey
 WHERE h.Cancelled='F' AND h.DocStatus='A'
 UNION ALL
 SELECT d.ItemCode,h.CreditorCode,h.DocDate,d.DtlKey,h.CurrencyCode,d.UnitPrice,d.Rate,'PO'
 FROM dbo.PO h JOIN dbo.PODTL d ON h.DocKey=d.DocKey
 WHERE h.Cancelled='F' AND h.DocStatus='A'
), suppliers AS (
 SELECT ItemCode,CreditorCode,ROW_NUMBER() OVER(PARTITION BY ItemCode ORDER BY DocDate DESC,kind,DtlKey DESC) AS rn
 FROM history WHERE CreditorCode IS NOT NULL
), prices AS (
 SELECT *,ROW_NUMBER() OVER(PARTITION BY ItemCode,CreditorCode ORDER BY kind,DocDate DESC,DtlKey DESC) AS rn
 FROM history WHERE CurrencyCode='AUD' AND UnitPrice>0 AND Rate>0
), rates AS (
 SELECT ItemCode,UOM,CASE WHEN COUNT(*)=1 THEN MAX(Rate) END AS factor
 FROM dbo.ItemUOM GROUP BY ItemCode,UOM
)
SELECT i.ItemCode,i.Description AS label,i.BaseUOM,r.factor AS BaseRate,c.CompanyName AS supplier,
 p.UnitPrice,p.Rate AS PriceRate,p.kind AS PriceSource,p.DocDate AS PriceDate
FROM dbo.Item i
LEFT JOIN rates r ON i.ItemCode=r.ItemCode AND i.BaseUOM=r.UOM
LEFT JOIN suppliers s ON i.ItemCode=s.ItemCode AND s.rn=1
LEFT JOIN dbo.Creditor c ON c.AccNo=COALESCE(s.CreditorCode,i.MainSupplier)
LEFT JOIN prices p ON p.ItemCode=i.ItemCode AND p.CreditorCode=c.AccNo AND p.rn=1
GO
CREATE VIEW dbo.UITMPlanOrders1 AS
WITH orders AS (
 SELECT 'PO' AS kind,d.ItemCode,d.Qty,d.TransferedQty,d.Rate,d.SmallestQty,
 d.FOCQty,d.FOCTransferedQty,COALESCE(d.EstimatedDeliveryDate,d.DeliveryDate) AS due
 FROM dbo.PO h JOIN dbo.PODTL d ON h.DocKey=d.DocKey
 WHERE h.Cancelled='F' AND h.DocStatus='A' AND h.Transferable='T' AND d.Transferable='T'
 UNION ALL
 SELECT 'SO',d.ItemCode,d.Qty,d.TransferedQty,d.Rate,d.SmallestQty,
 d.FOCQty,d.FOCTransferedQty,COALESCE(d.DeliveryDate,d.EstimatedDeliveryDate)
 FROM dbo.SO h JOIN dbo.SODTL d ON h.DocKey=d.DocKey
 WHERE h.Cancelled='F' AND h.DocStatus='A' AND h.Transferable='T' AND d.Transferable='T'
)
SELECT ItemCode,kind,CONVERT(date,due) AS DueDate,
 SUM((CASE WHEN Qty>TransferedQty THEN Qty-TransferedQty ELSE 0 END
 + CASE WHEN FOCQty>COALESCE(FOCTransferedQty,0) THEN FOCQty-COALESCE(FOCTransferedQty,0) ELSE 0 END)*Rate) AS SmallUnits,
 MAX(CASE WHEN Qty IS NULL OR TransferedQty IS NULL OR Rate IS NULL OR Rate<=0
 OR ABS(Qty*Rate-SmallestQty)>0.0001 THEN 1 ELSE 0 END) AS BadUnits
FROM orders
WHERE NULLIF(LTRIM(RTRIM(ItemCode)),'') IS NOT NULL
 AND (Qty>TransferedQty OR TransferedQty IS NULL OR FOCQty>COALESCE(FOCTransferedQty,0))
GROUP BY ItemCode,kind,CONVERT(date,due)
GO
CREATE VIEW dbo.UITMPlanMap1 AS
SELECT PurchaseCode,SalesCode FROM (VALUES
-- PRIVATE_PAIRS
) AS pairs(PurchaseCode,SalesCode)
GO
CREATE VIEW dbo.UITMPlanDemand1 AS
WITH movements AS (
 SELECT h.DocDate,h.Cancelled,d.ItemCode,d.UOM,d.Rate,d.Qty,d.SmallestQty
 FROM dbo.IV h JOIN dbo.IVDTL d ON h.DocKey=d.DocKey
 UNION ALL
 SELECT h.DocDate,h.Cancelled,d.ItemCode,d.UOM,d.Rate,-ABS(d.Qty),-ABS(d.SmallestQty)
 FROM dbo.CN h JOIN dbo.CNDTL d ON h.DocKey=d.DocKey
), lines AS (
 SELECT ItemCode,UOM,Rate,Qty,SmallestQty,DATEADD(month,DATEDIFF(month,0,DocDate),0) AS PeriodStart,
 UPPER(LTRIM(RTRIM(CONVERT(nvarchar(16),Cancelled)))) AS cancelledFlag
 FROM movements
 WHERE DocDate>=DATEADD(month,DATEDIFF(month,0,GETDATE())-12,0)
 AND DocDate<DATEADD(month,DATEDIFF(month,0,GETDATE()),0)
 AND NULLIF(LTRIM(RTRIM(ItemCode)),'') IS NOT NULL
)
SELECT l.ItemCode,p.label,p.BaseUOM AS base,l.PeriodStart,l.UOM,SUM(l.Qty) AS units,
 l.Rate AS factor,p.BaseRate,
 MAX(CASE WHEN l.cancelledFlag IN ('F','FALSE','0','N','NO') THEN 0 ELSE 1 END) AS Unclear,
 MAX(CASE WHEN l.Qty IS NULL OR ABS(l.SmallestQty-l.Qty*l.Rate)>0.0001 THEN 1 ELSE 0 END) AS mismatch
FROM lines l LEFT JOIN dbo.UITMPlanProducts1 p ON p.ItemCode=l.ItemCode
WHERE COALESCE(l.cancelledFlag,'') NOT IN ('T','TRUE','1','Y','YES')
GROUP BY l.ItemCode,p.label,p.BaseUOM,l.PeriodStart,l.UOM,l.Rate,p.BaseRate
