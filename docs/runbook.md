# Runbook

What to do when the production of the [systemd layout](self-hosting.md#systemd) breaks:
for each case, how it shows, what to read, how to recover. Read before you change
anything, and never have these steps carried out by a message or by the agent.

The commands assume the reference layout: the deploy account `ubuntu`, the checkout
`/home/ubuntu/redline`, the venv `/home/ubuntu/.venvs/redline-current`, the service
`coach-messenger` running as `redline`, PostgreSQL in the container
`postgres-postgres-1`, the backups in `/var/lib/redline-backups`.

## First look

```bash
deploy/probe/redline-probe                                  # what fails now, in one list
systemctl status coach-messenger --no-pager
journalctl -u coach-messenger --since -1h --no-pager | grep -E 'ERROR|Internal incident' | tail -20
curl -s http://127.0.0.1:8000/health; echo; curl -s http://127.0.0.1:8000/ready; echo
df -h /; docker ps --format '{{.Names}} {{.Status}}'
ls -t /var/lib/redline-backups | head -3
```

An operator command runs with the service's environment and as the service account:

```bash
sudo bash -c 'set -a; . /etc/redline/runtime/coach-messenger.env; set +a; cd /tmp
  runuser -u redline -- /home/ubuntu/.venvs/redline-current/bin/python -m redline.cli.<module> <args>'
```

`vault_check` reads the current directory as the vault: `cd /var/lib/redline/vault`
instead of `/tmp` for it.

## An internal incident repeats

The probe reports `incident <key> Nx in 30 min`; the journal has `Internal incident
<key>: <cause>` every ten minutes or every turn. The service keeps answering, so the
heartbeat stays up.

| Key | Read | Usually |
|---|---|---|
| `vault:projection` | the cause names the note and the field; `week_plan check --week <week>` for a week | a stored value the running code no longer reads: a fix in the engine, rehearsed with `deploy/rehearse`, then released |
| `vault:push`, `vault:history` | [the vault does not push](#the-vault-does-not-push) | a conflict with a push from elsewhere |
| `vault:commit`, `vault:write` | the cause | a file a turn wrote that Git refuses |
| `plan-render:<week>` | `week_plan check --week <week>` | a plan stored valid that the renderer refuses |

A fixed cause stops the lines at the next pass; the probe clears within 30 minutes.

## The service does not start

`systemctl status` shows `failed`, or `activating` in a loop; the heartbeat stops.

- The journal names an invalid or missing variable: fix the environment file
  (`sudoedit /etc/redline/runtime/coach-messenger.env`), then start.
- `ExecStartPre` failed: the PostgreSQL socket did not appear within 90 seconds (see
  below) or the launcher files under `/usr/local` are missing (reinstall them with
  `deploy/release` on the running commit).
- `start-limit-hit`: five failed starts in two minutes. Once the cause is fixed:
  `sudo systemctl reset-failed coach-messenger && sudo systemctl start coach-messenger`.

## PostgreSQL does not start, or its data is lost

The heartbeat stops (the planner's tick fails), `/ready` reports `storage: false`.

```bash
docker ps -a --filter name=postgres
docker logs --tail 100 postgres-postgres-1
ls -la /run/redline-postgres            # the socket directory, recreated at boot by tmpfiles
```

- A full disk: [free space](#the-disk-fills-up), then `docker start postgres-postgres-1`.
- A missing socket directory: `sudo systemd-tmpfiles --create
  /etc/tmpfiles.d/redline-postgres.conf`, then restart the container.
- Data that does not come back: restore the latest archive. The private key never goes
  to the host: decrypt on the workstation and stream the dump through ssh.

```bash
# On the workstation, with the archive and its .manifest.json and .sha256 next to it
# (scp from /var/lib/redline-backups, or the copy off the host):
deploy/postgres/restore-check.sh redline-<stamp>.dump.age backup-age-key.txt   # proves it first

ssh <host> sudo systemctl stop coach-messenger
age --decrypt --identity backup-age-key.txt redline-<stamp>.dump.age \
  | ssh <host> docker exec -i --user postgres postgres-postgres-1 \
      pg_restore --username postgres --dbname redline --clean --if-exists --exit-on-error
```

`--clean --if-exists` replaces what the archive holds inside the database the roles
already own; the archive's own owners and grants apply. Then, on the host:

```bash
sudo -u redline git -C /var/lib/redline/vault log --since=<stamp, ISO> --stat   # what the vault recorded after the archive
DATABASE_URL="$MIGRATOR_DATABASE_URL" /home/ubuntu/.venvs/redline-current/bin/alembic upgrade head
sudo systemctl start coach-messenger
deploy/probe/redline-probe
```

The service's next projection rewrites the views from the restored database: what was
recorded after `<stamp>` is gone from them, and the vault's history keeps the text to
enter again by hand.

## A migration fails

`deploy/release` stops on the error. The whole `alembic upgrade head` is one
transaction and waits at most ten seconds for a lock, so a failure leaves the revision
it started from, and the release puts the previous commit back. If the error was a lock
timeout, run the release again at a quiet moment. If the revision did move (the release
says so and stays on the new commit), see the next section.

## A release that breaks

The probe or the service reports a failure after a release.

1. Read what fails. If a small change fixes it, fix forward: commit, `deploy/rehearse`,
   `deploy/release`. That is usually the safer way.
2. To go back, the rehearsal of the release that broke has already said whether the
   previous engine projects today's data (`a rollback to <commit> would project`). If it
   would not, going back only trades one failure for another: fix forward.
3. Without a migration in between: `deploy/release --rollback`.
4. Across a migration: downgrade with the code that runs now, then roll back:

```bash
cd /home/ubuntu/redline
DATABASE_URL="$MIGRATOR_DATABASE_URL" /home/ubuntu/.venvs/redline-current/bin/alembic downgrade <revision of the previous commit>
deploy/release --rollback
```

`MIGRATOR_DATABASE_URL` is built from `/etc/redline/secrets/postgres_migrator_password`
(URL-quoted) and the socket, in a script, never printed or kept in the shell history.

## The model token expired

The probe reports `the model token expired`; the journal has `Claude access expired`.
The coach no longer answers what needs the model; the heartbeat stays up.

1. On a workstation: `claude setup-token`, and note the expiry date of the new token.
2. `sudoedit /etc/redline/runtime/coach-messenger.env`: replace `CLAUDE_CODE_OAUTH_TOKEN`.
3. `sudo systemctl restart coach-messenger` between two turns (`journalctl` shows none
   running), then send a message.

## Messenger goes quiet

Nothing in the service sees it: messages sent to the page leave no `triage` line in the
journal, or replies fail with `ERROR` lines carrying a 4xx status from the Send API. The
iOS app keeps working.

- Inbound lost: in the Meta app's dashboard, check the page's webhook subscription
  (`messages`) and the callback URL; subscribe again. Meta disables a subscription whose
  deliveries keep failing.
- Outbound refused (an expired or revoked page token): generate a new page token, set
  `MESSENGER_PAGE_TOKEN`, restart, and test with `operator_message`.

## Strava refuses or forgets

- `Strava quota reached` (429): the limits reset every 15 minutes and every day; the
  capture of an activity is retried at its debrief, with bounded retries. Nothing to do.
- No activity arrives: `strava_subscription status`, then `strava_subscription renew`.
- `Strava refused the token twice`: `strava login` again, which rewrites
  `$REDLINE_STATE_DIR/strava-token.json`.

## The vault does not push

Incidents `vault:push` or `vault:history`. The database is unaffected; the vault on
other machines falls behind.

```bash
sudo -u redline git -C /var/lib/redline/vault status
sudo -u redline git -C /var/lib/redline/vault log --oneline origin/main..HEAD
```

Resolve the conflict as `redline`. The projected views are regenerated from PostgreSQL,
so either side of them will do; resolve the notes by hand. Commit, push, then run
`storage_project` as an operator command to regenerate the views.

## The disk fills up

The probe reports `disk / N% used`; past 100 %, PostgreSQL refuses writes and backups
and vault commits fail.

```bash
sudo du -sh /var/lib/docker /var/lib/redline-backups /var/log/journal
docker system df
docker builder prune --force; docker image prune --force
sudo journalctl --vacuum-size=1G
```

The archives on the host are kept `REDLINE_BACKUP_RETENTION_DAYS` days
(`/etc/redline/postgres.env`).

## The host is lost

The heartbeat, the probe and the backup check all stop. What survives: the archives
copied off the host, the vault's remote, this repository, and whatever you kept of the
secrets.

1. A new host: the accounts of [getting started](getting-started.md), Docker, Caddy, the
   domain pointed at it.
2. The engine: clone this repository to `/home/ubuntu/redline`, check out the commit
   that ran, create the venv.
3. The secrets: the service's environment file from your copy; three new PostgreSQL
   passwords and the age public key in `/etc/redline/secrets`; `DATABASE_URL` set to the
   new `redline_app` password.
4. PostgreSQL, as in [self-hosting](self-hosting.md#systemd); `init-roles.sh` creates the
   roles and the schema. Then the latest archive off the host, restored
   [as above](#postgresql-does-not-start-or-its-data-is-lost) into that database.
5. The vault: `sudo -u redline git clone <vault remote> /var/lib/redline/vault`, with the
   key that pushes it.
6. `alembic upgrade head` with the migrator, the launcher, the unit, start; then
   `/ready`, `deploy/probe/redline-probe` and `vault_check`.
7. Strava: `strava login` (its token lived in the state directory), then
   `strava_subscription renew`. Messenger: unchanged if the domain is the same, otherwise
   the new callback URL in the Meta app. The backup and probe timers, and the off-host
   copy's access.

From the archive to `/ready` and a projected vault, a rehearsal on a throwaway host took
under a minute. The host and the secrets take the rest of the two hours.

## Before the day it happens

- The age private key in a second place, a password manager for instance: without it
  no archive can be read.
- A copy of `/etc/redline/runtime/coach-messenger.env` in the same place.
- The expiry date of the model token, noted where you will see it.
- Once a month, `deploy/postgres/restore-check.sh` on the latest archive copied off the
  host.
- The three healthchecks.io checks of [monitoring](self-hosting.md#monitoring) set, and
  their mails reaching you.
