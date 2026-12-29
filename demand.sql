CREATE VIEW dbo.UITMForecastDemand1 AS
WITH catalogue AS (
 SELECT ItemCode,MAX(ItemDescription) AS label,MAX(ItemBaseUOM) AS base
 FROM dbo.vItem GROUP BY ItemCode
), rates AS (
 SELECT ItemCode,UOM,CASE WHEN COUNT(*)=1 THEN MAX(Rate) END AS factor
 FROM dbo.ItemUOM GROUP BY ItemCode,UOM
)
SELECT d.ItemCode,i.label,i.base,DATEADD(month,DATEDIFF(month,0,h.DocDate),0) AS PeriodStart,
 d.UOM,SUM(d.Qty) AS units,d.Rate AS factor,br.factor AS BaseRate,
 CASE WHEN UPPER(LTRIM(RTRIM(CONVERT(nvarchar(16),h.Cancelled)))) IN ('F','FALSE','0','N','NO') THEN 0 ELSE 1 END AS Unclear,
 SUM(CASE WHEN d.SmallestQty IS NOT NULL AND ABS(d.SmallestQty-d.Qty*d.Rate)>0.0001 THEN 1 ELSE 0 END) AS mismatch
FROM dbo.IVDTL d JOIN dbo.IV h ON h.DocKey=d.DocKey
LEFT JOIN catalogue i ON i.ItemCode=d.ItemCode
LEFT JOIN rates br ON br.ItemCode=d.ItemCode AND br.UOM=i.base
WHERE h.DocDate>=DATEADD(month,DATEDIFF(month,0,GETDATE())-12,0)
 AND h.DocDate<DATEADD(month,DATEDIFF(month,0,GETDATE()),0)
 AND d.Qty>0 AND d.LocalSubTotal>0 AND NULLIF(LTRIM(RTRIM(d.ItemCode)),'') IS NOT NULL
 AND COALESCE(UPPER(LTRIM(RTRIM(CONVERT(nvarchar(16),h.Cancelled)))),'') NOT IN ('T','TRUE','1','Y','YES')
GROUP BY d.ItemCode,i.label,i.base,DATEADD(month,DATEDIFF(month,0,h.DocDate),0),d.UOM,d.Rate,br.factor,h.Cancelled
