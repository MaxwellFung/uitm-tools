CREATE VIEW dbo.UITMForecastStock1 AS
WITH rates AS (
 SELECT ItemCode,UOM,CASE WHEN COUNT(*)=1 THEN MAX(Rate) END AS factor
 FROM dbo.ItemUOM GROUP BY ItemCode,UOM
), catalogue AS (
 SELECT ItemCode,MAX(ItemDescription) AS label,MAX(ItemBaseUOM) AS base
 FROM dbo.vItem GROUP BY ItemCode
)
SELECT b.ItemCode,i.label,i.base,b.Location,b.UOM,b.BalQty,r.factor,br.factor AS BaseRate
FROM dbo.vItemBalQty b
LEFT JOIN catalogue i ON i.ItemCode=b.ItemCode
LEFT JOIN rates r ON r.ItemCode=b.ItemCode AND r.UOM=b.UOM
LEFT JOIN rates br ON br.ItemCode=b.ItemCode AND br.UOM=i.base
WHERE b.BalQty<>0 OR b.BalQty IS NULL
