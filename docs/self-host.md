# Run deprecation-watch on your own server

The default path is [GitHub Actions](../.github/workflows/deprecation-watch.yml), which needs no
server. Use this page only if you want a daily run on a machine you already have (VPS, EC2, a
home server). Python 3.11+ is required. Install and test first, as in the README:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp projects.example.yaml projects.yaml
deprecation-watch validate --config projects.yaml
deprecation-watch check --config projects.yaml --dry-run
```

`--dry-run` only prints the report. It opens no issue, calls no webhook and writes no state.

## cron (every day at 11:00)

```cron
0 11 * * * cd /opt/deprecation-watch && .venv/bin/deprecation-watch check --config projects.yaml >> watch.log 2>&1
```

## systemd timer

```ini
# /etc/systemd/system/deprecation-watch.service
[Service]
Type=oneshot
WorkingDirectory=/opt/deprecation-watch
EnvironmentFile=-/opt/deprecation-watch/.env
ExecStart=/opt/deprecation-watch/.venv/bin/deprecation-watch check --config projects.yaml
SuccessExitStatus=10

# /etc/systemd/system/deprecation-watch.timer
[Timer]
OnCalendar=*-*-* 11:00:00
Persistent=true
[Install]
WantedBy=timers.target
```

`SuccessExitStatus=10` is required: the CLI exits `10` when there are alerts, and that is a
successful run. Exit `20` (an official source is unhealthy) should still fail the unit.

Optional API keys and webhook settings belong in the `EnvironmentFile` (see
[`.env.example`](../.env.example)), never in the unit file itself.
