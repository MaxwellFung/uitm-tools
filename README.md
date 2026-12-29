# UITM Tools

Live restock forecasts for the UITM Windows installation. The server uses the existing AutoCount invoice runtime and read-only SQL reporting views. Caddy handles HTTPS.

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

* If both UITM recovery tasks exist this restarts them, checks TLS and leaves the
  installed code and secrets intact. It does not deploy a new app version.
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

The website password is verified with a salted PBKDF2 hash. Users share this password. Browser sessions expire after eight hours or a server restart. The password survives restarts. The invoice API retains its own credential. Keep private deployment archives, keys.json, dns.env and website.auth out of version control.

See [Recovery.txt](Recovery.txt) for diagnostics, rotation and rollback. A full fresh deployment also needs the existing invoice runtime, Caddy configuration and SQL setup described in [README.txt](README.txt). For the combined installation use Bootstrap.ps1.

## Tests

Run `python -m unittest test_forecast` for the forecast math. The browser smoke test uses synthetic data and needs FastAPI, Uvicorn, Playwright and Chrome. Run `python test_web.py` on a development machine.
