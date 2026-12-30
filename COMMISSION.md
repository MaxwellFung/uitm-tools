# Commission

Run `./preview.command`, sign in with `demo` on loopback and choose Commission.
The preview reads an optional private policy from
`~/uitm-tools-local/commission-policy.json` and generates synthetic payments.
Without that file it uses generic agents and targets. Keep company rates, ledgers
and credentials outside the checkout.

## Production prerequisites

The live report reads dbo.UITMCommission1 using the stock reader. Run the one-time
server setup to install commission-view.sql and update legacy supervisors.
Rows use positive pretax invoice amounts from January 2026 and allocations linked
through ARInvoiceDTL. Missing costs, mismatched allocations, early payments and
invoices with applied credits require review. These are provisional estimates.
Reconcile prior balances, unlinked receipts, tax, group targets and brand mappings
before payment. Optional policy keys brand_map and rental_items identify known
brand aliases and rental codes.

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
- Optional `commission-ledger.json` overrides live reads and contains months, lines and optional adjustments as below.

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


## Target schedules

The original monthly target table applies to 2027. To replace it with dated
schedules, set `targets_by_year` in the private policy. Each year key maps to
an object with `targets` (principal rows in rep order) and optional `group_target`.
Include each applicable year. Missing schedules leave target-based rates pending.
Collections use the invoice-year schedule. Future months show targets only and
do not read invoices, adjustments or prior pending receipts.

An optional private `commission-targets.json` maps YYYY-MM keys to objects
of sales agent code and monthly RM target, including the manager code. Each
listed month replaces the annual schedule for that month. Omitted agents
remain pending. Receipts use the invoice month for the earned rate.

## Manage rules

Open Commission → Manage rules. All signed-in users can edit one shared draft per year.
Select an existing year or copy it to a new year. Copying carries forward targets,
product filters, notes and overrides as well as rates. A new year appears in the
report and Excel month selector after publication. Drafts do not affect payouts.

- **Sales checkpoints.** Start at 0% and enter increasing minimum achievements.
  The highest reached rate applies to all eligible collections. Blank means review,
  0 means no commission. Individual scales supersede the rep default. The manager
  has a separate scale for team sales.
- **People & targets.** Use unique AutoCount agent codes. A monthly override
  takes priority over the sum of principal rows. Clear a value to inherit the
  principal total. The last person is the manager. Name changes preserve
  attribution when the code stays the same.
- **Eligibility.** Define the minimum gross margin, collection window and payment
  timing. Standard sales contribute to targets before margin and payment checks.
  Explicit replacement rules for excluded agents can pay the manager.
- **Special rules.** A sale must match every filled filter. Values in a field are
  alternatives, matched exactly without case sensitivity. The first matching
  replacement removes both standard and override amounts and removes that sale
  from standard targets. Additional bonuses stack. To exclude sales, set both
  recipients to No payout in a replacement rule. Use the arrows to change priority.
  Choose each recipient's percentage, separate target checkpoints on matching
  sales, RM per verified unit, or successive unit bonuses. The latter reset
  each year per recipient and rule. Units beyond the list require review.
- **Annual pools.** Set checkpoints against each principal's year-to-date standard
  sales. The dashboard and Excel show indicative amounts outside monthly totals.
- **Preview.** Compare the same month of receipts under the published rules
  and the draft. For a future policy, choose an earlier month to simulate it.
  This replaces the comparison year's invoice rules in the simulation. Prior-year
  invoices keep their original rules. The preview is a single month, not a
  forecast or a frozen payroll statement.
- **Publish.** Confirm the invoice year. This recalculates that year's historical
  reports and affects payments collected later. It never posts to AutoCount.
  Review changes to previously paid periods separately. The confirmation expires
  after 15 minutes and is bound to the session, exact draft and revision.
  A concurrent draft or publication requires reopening the editor.
- **Version history.** Load a previous version and preview it to republish as
  a new version. The initial 2026/2027 schedules come from the private files
  until first publication. An original snapshot is retained then.

Server state lives under `C:\Program Files\UITM Uptime\releases\commission-rules`,
a non-versioned directory under the restricted deployment state folder.
Back it up along with the private input files. Each YYYY.json holds draft and
version history. A same-directory atomic replacement commits each change. The
startup health check tests write access with an empty temporary file.
The preview server uses temporary storage that disappears when it stops.
