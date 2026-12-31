# UITM Tools

Live restock forecasts for the UITM Windows installation. The server uses the existing AutoCount invoice runtime and read-only SQL reporting views. Caddy handles HTTPS.

## Local preview

Run `./preview.command` on macOS, then open http://127.0.0.1:8766 and enter `demo`.
The preview uses sample products and a one-second delay to show the loading state.
It runs on this Mac only and needs no Windows or SQL connection. Refresh for HTML, CSS
and JavaScript edits. Press Control+C to stop. Requires Python 3 with FastAPI and Uvicorn.

### Planning tabs

Nina Stock Planning retains its four-month forecast. Chee San Stock Planning uses six months, selected buffer and completed-month sales. The second tab appears once the original three read-only views are available. The preview uses a separate in-memory snapshot. The installed supervisor delivers both calculators in forecast.py and the endpoints in site_server.py.

For a one-time upgrade, run `python3 prepare_planning.py | pbcopy` from the checkout on the Mac. It uses the locally reviewed purchase-to-sales item mapping in `~/uitm-tools-local/receipt-map.json`. Paste into Windows PowerShell on DB-SERVER using the SQL administrator account. The transaction creates any missing reporting views in AED_UITSB, grants SELECT to the existing reader and checks the mapped suppliers and vial units. It refuses to overwrite changed definitions. No accounting records are updated. Refresh and sign in after deployment. If setup fails, Nina remains independent.

Chee San uses UITMPlanDemand1 for signed invoice quantities including zero-value lines, less credit note quantities in the month of credit. Cancelled documents and the current month are excluded. Nina keeps UITMForecastDemand1. Until the fourth view is installed, Chee San shows a warning and continues using the previous demand view. After setup, refresh to load the new calculation. See [Commission](COMMISSION.md) for the independent private ledger configuration.

The planner uses outstanding active transferable lines, converts base quantities using document rates and applies mapped receipts once. Incoming includes overdue lines, but only dated future months reduce projected purchases. Check open supply before placing new orders. Past and undated customer orders count as backlog. The most recent purchase supplier takes precedence over the catalogue default. Prices are the latest positive AUD purchase invoice unit price for that supplier, falling back to purchase orders, converted to the base unit and rounded to cents. These are estimates. The planner never places orders. The combined product, code and supplier search, 1–12 month lookback and 1, 2 or 3 month buffer also apply to Excel export.

## Continuous delivery

Run Bootstrap.ps1 once as Administrator from this checkout on DB-SERVER to enable deployment.
This updates the existing forecast task's launcher. The site restarts briefly. Browser sessions survive updates that use the same session store.
No additional inbound firewall rule, GitHub runner or administrator credentials on GitHub are required.
When using a private repo add -PrivateRepo. Enter a fine-grained, repository-only GitHub token
with read access to Actions and Contents at the masked prompt. It stays in the restricted
Uptime directory. Repeat with a replacement token before expiration. Without repository access
the server retains the installed version. A token is optional for a public repository. For fast checks on an existing installation, run
`./Enable-Deploy.ps1 -PrivateRepo` from a verified current checkout in elevated Windows PowerShell.
The switch also works on public repositories. Use a fine-grained token limited to this repository
with Actions and Contents read access. The supervisor uses conditional requests and backs off on errors.
Changing deploy.py on GitHub alone does not replace a running supervisor.

Develop on the Mac, commit and push to main. GitHub Actions runs the Windows checks. The
server checks GitHub every five seconds with a read-only token or every two minutes without one. It requires a successful push run for the current
main SHA. It downloads that exact archive, extracts only the fixed list in deploy.py, and
starts a temporary candidate on 127.0.0.1 port 18766. The candidate verifies SQL access,
builds a usable forecast and answers a local HTTP probe. Only then does the supervisor
restart the live app on port 8766. A failed preflight leaves the old app up, and failed
startup restores the previous version. A rejected revision is skipped until a new commit.
The supervisor keeps one previous release. This is a brief restart, not a zero-downtime switch.

Check /health/version for the active SHA and see the releases/deploy.log file in the
UITM Uptime folder for deployment activity. To roll back from your Mac, revert the bad
commit and push the revert to main. To return to the original local application, run
Enable-Deploy.ps1 -Disable on the server. This stops delivery until Bootstrap.ps1 runs again.

**Scope and trust.** Only app Python, HTML, CSS, JS and the logo deploy automatically.
Review SQL migrations, dependencies, HTTPS and installer changes separately on the server.
Anyone able to merge to main can run application code under the Windows reader identity.
Protect main, restrict write access, require review and keep the repository under your control.
CI uses synthetic data. Changes requiring new packages or schema must be backward-compatible
until those changes have been applied. The web password stays stable between releases.

## One-command setup or restart

On DB-SERVER use an elevated 64-bit Windows PowerShell session. From this checkout run

```powershell
.\Bootstrap.ps1
```

This targets the existing office host, AutoCount A2006 instance and AED_UITSB company database.
It cannot reinstall Windows, AutoCount, or restore accounting records. The network must
already resolve the configured DuckDNS name to the fixed LAN address. The installer
needs internet access for missing downloads and a Windows administrator with SQL setup
rights for new reporting objects. Keep PowerShell execution within your organization’s policy.

* Existing recovery installations activate the deployment supervisor on the first run.
  Subsequent runs restart the tasks or upgrade the supervisor.
* If the original UI runs in console windows, leave them open until prompted.
* On a clean app install the script obtains Microsoft's signed ODBC MSI if needed,
  Python and hashed Windows wheels, Caddy with DuckDNS support, and the invoice API.
  Complete the ODBC setup wizard if it appears. If readonly does not exist choose
  a new Windows password for that local account. Keep it for scheduled tasks.
* If SQL reporting objects are missing review prepare_database.py and both view
  definitions. YES authorizes the additions in the AutoCount database. Existing
  view definitions and business rows are not replaced. No SQL port is opened.
* The inbound Caddy rule permits TCP 8443 from 192.168.1.0/24. The API listens
  on loopback. Use the new website password you choose at setup. The Git checkout
  contains no private website verifier, invoice key or DNS credentials.
* A partial installation is left for inspection. Follow Recovery.txt before retrying.
  Check the application after an approved reboot. AutoCount SQL must start automatically.

## Alternative ZIP upgrade for the original console installation

1. Extract the entire ZIP into a new folder. Leave the original installation intact.
2. On DB-SERVER, right-click **Enable-Recovery.cmd** and choose **Run as administrator**. Do not run Setup.cmd again.
3. Supply the Windows password for the existing readonly account and the current DuckDNS token. When prompted, stop both old consoles with Ctrl+C. Leave SQL Server running.
4. Choose a website password if prompted. Private packages may already contain an offline password verifier. After PASS, open your existing HTTPS address and check the forecast.

The installer copies the new site to a separate restricted directory, creates two visible Task Scheduler entries, and replaces the invoice API key. Update any external invoice clients. No change to the Windows account password or SQL views is needed. The old launchers are for rollback only.

## Operation

The website password is verified with a salted PBKDF2 hash. Users share this password. Browser sessions last 24 hours from sign-in or the latest Commission unlock. The server stores only session digests and expiry times in releases/portal-sessions.sqlite3 across restarts. Signing out revokes both cookies. On a shared device always sign out before leaving. The invoice API retains its own credential. Keep private deployment archives, keys.json, dns.env and website.auth out of version control.

See [Recovery.txt](Recovery.txt) for diagnostics, rotation and rollback. A full fresh deployment also needs the existing invoice runtime, Caddy configuration and SQL setup described in [README.txt](README.txt). For the combined installation use Bootstrap.ps1.

## Tests

Run `python -m unittest test_forecast` for the forecast math. The browser smoke test uses synthetic data and needs FastAPI, Uvicorn, Playwright and Chrome. Run `python smoke_web.py` on a development machine.
