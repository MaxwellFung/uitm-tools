# Commission

Run `./preview.command`, sign in with `demo` on loopback and choose Commission.
The local preview uses the verifier in `~/uitm-tools-local/commission-access.auth`
when present and otherwise uses `demo-commission` for synthetic reports.
The preview reads an optional private policy from
`~/uitm-tools-local/commission-policy.json` and generates synthetic payments.
Without that file it uses generic agents and targets. Keep company rates, ledgers
and credentials outside the checkout.

## Production prerequisites

Commission requires both a signed-in website session and a separate password.
Install a passwords.verifier record as `commission-access.auth` in the private
directory. Without that file all Commission data stays locked. Replacing
the verifier invalidates existing Commission tickets. Browser access lasts 24 hours from unlock, including across tab changes, refreshes and deployments. Lock revokes Commission access while retaining stock access. Sign out revokes both. Non-browser API tickets still expire after 30 minutes.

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

The report and Excel export require an unlocked Commission session.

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
Every commission component waits for full settlement of all positive lines
for the same customer and invoice, including lines ineligible for commission.
The invoice month's rate applies. Partial receipts pay zero. Pending RM shows
the entire estimated award after credits and is separate from Commission RM.
The last receipt or linked credit clearing the balance sets the payout date.
Settlement after the collection deadline earns zero. Fully credited invoices
earn zero. Later returns reverse only the excess at the original rates.
Use the invoice detail base for the settled line, not as a sum of OR amounts.
Legacy proportional-payment settings no longer apply. Historical reports
recalculate, so reconcile previously issued payments before using these totals.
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

## Excel export

**Export Excel** downloads a snapshot of the selected collection month using
the same receipt data and published policies as the report. The workbook has six tabs.

- **Summary** shows dashboard totals, commission by person and type, pending
  amounts, adjustments, review items and report notes. Standard collections
  exclude manager overrides and additional bonuses on the same payment.
- **Invoice details** can be filtered by rep, invoice, OR, credit note or status.
  A receipt may appear for more than one recipient or rule. SM invoices still
  count in the summary and stay out of the breakdown.
- **Annual incentives** shows year-to-date results, each checkpoint and the
  annual policy notes. The pool is an estimate outside monthly pay.
- **Targets and rates** lists effective targets for all 12 months, rates and
  principal targets. Blank targets are pending.
- **Eligibility** includes margin and timing requirements, exclusions, rental
  codes and customer increases.
- **Special rules** lists rules in priority order with their conditions and
  payouts for the rep and manager. Disabled rules are labeled.

Earlier invoice years appear in the last three tabs when relevant to this
month's report. Excel formulas sum the payout columns. Edit rules on the site
and export again to recalculate individual transactions.

## Manage rules

Open Commission → Manage rules. Users who unlock Commission can edit one shared draft per year.
Choose **+ New year** to copy people, targets, exceptions and other rules from the
selected year. Save the draft to keep it. A new year becomes available in reports
and Excel after preview and publication. Drafts leave the published report unchanged.

- **Targets & rates.** Enter one monthly amount to set all 12 months at once.
  A range means the person has different targets during the year. Choose Edit
  to see the exact schedule, change specific months or edit checkpoints together
  with the target. Clear a target to inherit the sum of principal targets where
  available. The manager has a separate team target and scale.
- **Checkpoints.** The highest minimum reached sets the rate on eligible collections.
  Start at 0% and use increasing minimums. A blank rate requires review, while
  0 pays no commission. Editing one person's rates creates a personal scale.
  Edit shared rates to update all representatives still using the common scale.
  Names and unique AutoCount agent codes are under Person details.
- **Year options.** Delete a newly added draft or a published future year after
  confirmation. Original years and published years that have begun are protected.
  Deleted files move to the private rule store's deleted subfolder for recovery.
  Discard draft removes only unpublished changes to an existing plan.

Open **Other rules** for the remaining settings.

- **Eligibility.** Define the minimum gross margin and collection window. Standard sales contribute to targets before margin and payment checks.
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
- **Year options → Version history.** Load a previous version and preview it to republish as
  a new version. The initial 2026/2027 schedules come from the private files
  until first publication. An original snapshot is retained then.

Server state lives under `C:\Program Files\UITM Uptime\releases\commission-rules`,
a non-versioned directory under the restricted deployment state folder.
Back it up along with the private input files. Each YYYY.json holds draft and
version history. A same-directory atomic replacement commits each change. The
startup health check tests write access with an empty temporary file.
The preview server uses temporary storage that disappears when it stops.

## Customer increases and receipt detail

Run Enable-CommissionDetails.ps1 once on DB-SERVER as the SQL administrator,
with Customer (exact debtor code), Name and Increase (percentage). The installer
creates dbo.UITMCommission2 and grants the existing reader SELECT on that view.
It verifies the OR allocation keys and writes the initial increase in the private
commission-customers.json file. It preserves the original view and accounting
data. Reopening Commission picks up the new view without a service restart.
Until then, the original view has no OR numbers or amounts for credits. The
report flags that limitation and holds credited invoices for review.

The Customer increases section under Other rules applies the invoice year's
percentage to every calculated rep and manager commission before cumulative
rounding. Each debtor code can have one increase. Sales, targets, manual
adjustments and annual pools stay unchanged. Existing annual rules without a
customer setting inherit the setup list. An explicitly published list, including
an empty one, takes priority. New years copy the selected year's list.

The website and Excel breakdowns omit SM-prefixed invoices while totals retain
them. An imported payment accepts an optional third field for its OR number.
An invoice line may also contain credits such as
`"credits": [["2027-01-08", 20, "CN-1"]]`. Each amount is positive.

Credit notes reduce qualifying sales, product volume in RM and annual sales in
the month issued. Original invoice-month rates apply to receipts and reversals.
A credit reduces outstanding money first. Commission on previously paid amounts
above the new balance is reversed in the credit month. A full-payment rule
settles on the reduced net amount when cleared by the deadline. Partial returns
prorate the original award by value and do not renumber progressive unit awards.
Do not also post a manual adjustment for the same reversal.

The view prefers original sales document links. If incomplete it uses verified
AR allocations that reconcile to the credit total, never both for the same note.
Unmatched returns with a mapped agent and product reduce qualifying sales but
require review of any paid commission. Check unmatched agents, questionable
allocations, missing costs and credits exceeding the original line before payout.
