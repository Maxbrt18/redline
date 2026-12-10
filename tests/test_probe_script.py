"""`deploy/probe/redline-probe`: what the heartbeat cannot see, reported once per state.

The probe runs against stand-ins for curl, journalctl and df: the pings it would send
are logged, never sent.
"""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from conftest import ENGINE_ROOT

SCRIPT = ENGINE_ROOT / "deploy" / "probe" / "redline-probe"
PING = "https://hc-ping.example.invalid/probe-check"

pytestmark = pytest.mark.skipif(not shutil.which("bash"), reason="bash is needed")

STUBS = {
    # `/ready` answers as $FAKE_READY says; any other URL is a ping, logged with its body.
    "curl": """\
url="" body=""
while [ $# -gt 0 ]; do
  case "$1" in
    --data-raw) body="$2"; shift ;;
    http*) url="$1" ;;
  esac
  shift
done
case "$url" in
  */ready) [ "$FAKE_READY" = ok ] ;;
  *) printf 'ping %s\\n%s\\n' "$url" "$body" >> "$LOG" ;;
esac
""",
    "journalctl": 'cat "$FAKE_JOURNAL"\n',
    "df": 'printf "Use%%\\n %s%%\\n" "$FAKE_DISK"\n',
}


@pytest.fixture
def probe(tmp_path):
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in STUBS.items():
        (stubs / name).write_text("#!/bin/sh\n" + body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    backups = tmp_path / "backups"
    backups.mkdir()
    (backups / "redline-20300101T000000Z.dump.age").write_bytes(b"")
    journal = tmp_path / "journal"
    journal.write_text("INFO a quiet half hour\n", encoding="utf-8")

    class Probe:
        pass
    p = Probe()
    p.log, p.journal, p.backups = tmp_path / "log", journal, backups
    p.log.touch()
    p.env = {"PATH": f"{stubs}:{os.environ['PATH']}", "LOG": str(p.log),
             "FAKE_READY": "ok", "FAKE_JOURNAL": str(journal), "FAKE_DISK": "12",
             "REDLINE_BACKUP_DIR": str(backups), "REDLINE_PROBE_PING_URL": PING}
    p.run = lambda: subprocess.run(["bash", str(SCRIPT)], env=p.env, capture_output=True,
                                   text=True, timeout=60)
    return p


def _age(path: Path, minutes: int) -> None:
    then = time.time() - minutes * 60
    os.utime(path, (then, then))


def test_a_service_that_holds_pings_the_check(probe):
    done = probe.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == "probe: ok\n"
    assert probe.log.read_text().splitlines()[0] == f"ping {PING}"


def test_an_incident_that_repeats_fails_the_check_with_its_key_only(probe):
    probe.journal.write_text(
        "ERROR Internal incident vault:projection: week 2030-W32 refused\n" * 3
        + "ERROR Internal incident plan-render:2030-W33: rendering failed\n",
        encoding="utf-8")
    done = probe.run()
    assert done.returncode == 1
    log = probe.log.read_text()
    assert log.startswith(f"ping {PING}/fail\n")
    assert "incident vault:projection 3x in 30 min" in log
    assert "plan-render" not in log  # once is not a repetition
    assert "refused" not in log  # the text of an incident never leaves the host


def test_every_failure_is_named_in_one_report(probe):
    probe.env.update(FAKE_READY="down", FAKE_DISK="91")
    probe.journal.write_text("ERROR Claude access expired: on the server, run ...\n",
                             encoding="utf-8")
    _age(next(probe.backups.iterdir()), 180)
    done = probe.run()
    assert done.returncode == 1
    assert done.stdout.splitlines() == [
        "probe: /ready does not answer 200",
        "probe: the model token expired (claude setup-token)",
        "probe: no backup in the last 120 min",
        "probe: disk / 91% used",
    ]
    assert probe.log.read_text().startswith(f"ping {PING}/fail\n")


def test_without_a_check_the_probe_only_prints(probe):
    del probe.env["REDLINE_PROBE_PING_URL"]
    probe.env["FAKE_READY"] = "down"
    done = probe.run()
    assert done.returncode == 1
    assert "probe: /ready does not answer 200" in done.stdout
    assert probe.log.read_text() == ""
