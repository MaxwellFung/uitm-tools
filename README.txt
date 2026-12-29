UITM live forecast pilot | DB-SERVER | AED_UITSB

Requires the existing C:\AutoCount-Invoices installation, DB-SERVER\readonly,
ODBC Driver 18 and the existing Caddy HTTPS proxy. No raw workbook, passwords,
certificates or invoice data are included.

1. Extract All to a new folder. Review stock.sql and demand.sql before applying.
   Run Setup.cmd as administrator once. It copies the app to Program Files.
   YES creates two views and grants their SELECT rights only to the existing
   reader. No source rows are edited. A failed SQL preflight rolls back both.
   To retry after cancellation or SQL failure, use elevated PowerShell:
   C:\AutoCount-Invoices\runtime\python.exe -B 'C:\Program Files\UITM Forecast\setup_views.py'
2. Once setup succeeds, stop ONLY the original API on port 8766 with Ctrl+C.
   Leave Caddy running. In the extracted folder double-click Launch.cmd and
   enter the readonly Windows password. Alternatively in a readonly cmd window:
   "C:\Program Files\UITM Forecast\Run.cmd"
3. Visit https://192.168.1.13:8443/ using a browser that trusts Caddy's CA.
   Never ignore a certificate warning. Use the website key shown by Run.cmd.
   This key is shared by approved forecast users. It stays in page memory.
   The invoice API continues to use a separate X-API-Key. Both keys rotate on
   restart. Sign out clears the key from the page. Do not publish on the Internet.
4. Verify results against the same date's Stock Balance by Location and invoice
   reports before ordering. Review a simple item, a multi-UOM item and a
   cancelled invoice. Check that WH11 is the purchase warehouse. COSG, LOAN
   and HQ are separate. Location labels remain codes pending business confirmation.
   The page includes nonzero stock or sales in the selected months. A missing
   stock record for a sold item is flagged. For a stocked item with quantities
   only outside WH11, WH11 is treated as zero. Verify that convention locally.
   Sales count positive Qty and positive LocalSubTotal on noncancelled invoices,
   excluding blank item codes. No additional posting-status filter is assumed.
   Monthly demand includes zero-sale months. A month absent across the entire
   sales feed blocks recommendations. Check that the first month is complete.
   Rates convert to the base unit, using invoice rates for sales. BalQty is
   assumed to be in its row UOM. Validate rates and quantities against AutoCount.
   Purchases cover the next three calendar months using current WH11 quantities,
   with no partial-month depletion, lead time, pending POs or safety stock.
   Refresh runs every 5 minutes while visible. The server cache lasts 10 seconds.
5. This launches interactively. Keep both consoles running. To revert, stop the
   new API and run C:\AutoCount-Invoices\Start.cmd as readonly. The added views
   remain until your DBA drops dbo.UITMForecastDemand1 and dbo.UITMForecastStock1.
   This package does not register a startup task or modify Caddy, Windows
   firewall, existing API code, the source website or any invoice/stock rows.
