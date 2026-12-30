# Commission

Run `./preview.command`, sign in with `demo` on loopback and choose Commission.
The preview reads an optional private policy from
`~/uitm-tools-local/commission-policy.json` and generates synthetic payments.
Without that file it uses generic agents and targets. Keep company rates, ledgers
and credentials outside the checkout.

## Production prerequisites

The stock views cannot establish payment dates, cost or allocations. Run
`Check-Commission.ps1` on the database machine to identify available columns.
It reads metadata only. Validate payment links, credit reversals, product
classifications, test conversion, margin and historical statements with finance
before generating a ledger. No automatic SQL import is enabled.

The installation and deployment file lists include commission.py. Existing
supervisors using the older file list need an update before deploying this
module. Keep the private directory outside releases, restricted to administrators,
SYSTEM and read access for the dedicated service identity. Use
`C:\Program Files\UITM Uptime\private` with these local files.

All signed-in website users can view the commission report and download the Excel export. Both use the same session as stock planning.

- `commission-policy.json` uses the arrays in preview.sample_commission. The
  manager is last. Monthly principal targets, proposed rate pairs and LiverScan
  unit targets share the roster order. Set group_target explicitly. Annual entries
  contain principal, 2026 target, 80% pool, full pool, 2027 target and proposed pool.
- `commission-ledger.json` contains months, lines and optional adjustments as below.

```json
{
  "months": ["2026-12", "2027-01"],
  "lines": [
    {"invoice":"DEMO-1","line":1,"agent":"A","customer":"Example",
     "item":"Example","principal":"Demo","date":"2026-12-12",
     "net":"100.00","cost":"72.00","payments":[["2027-01-10","55.00"]]}
  ],
  "adjustments": [
    {"period":"2027-01","agent":"A","invoice":"DEMO-1","reason":"Approved credit","amount":"-0.10"}
  ]
}
```

Provide complete calendar-year history plus preceding invoice months needed
for allocations, their monthly targets and year-to-date machine positions.
Use one row per invoice line, positive RM net of tax, total historical line
cost, and each allocated receipt exactly once. Supply integer units for machine
sales, verified tests for reagents and a boolean rental flag for leases.
Amounts use the invoice month's rate and cumulative half-up rounding.
Record signed commission corrections separately for each affected payee.
Annual incentive pools are indicative and excluded from payouts.
Unknown tiers, costs and missing rates require review. The source month list
must only include complete snapshots. Reconcile with approved payouts first.
