"""The systemd units of `deploy/`: what a reboot or a slow dependency needs from them."""

import os

from conftest import ENGINE_ROOT

UNITS = ENGINE_ROOT / "deploy" / "systemd"


def _directives(unit: str, key: str) -> list[str]:
    text = (UNITS / unit).read_text(encoding="utf-8")
    return [line.split("=", 1)[1] for line in text.splitlines() if line.startswith(f"{key}=")]


def test_the_service_starts_after_docker_and_waits_for_the_database_socket():
    assert any("docker.service" in value.split() for value in _directives(
        "coach-messenger.service", "After"))
    waits = [value for value in _directives("coach-messenger.service", "ExecStartPre")
             if "/run/redline-postgres/.s.PGSQL.5432" in value]
    assert len(waits) == 1
    assert waits[0].startswith("/usr/bin/timeout ")
    bound = int(waits[0].split()[1])
    assert bound < int(_directives("coach-messenger.service", "TimeoutStartSec")[0])


def test_the_probe_runs_from_the_checkout_on_its_timer():
    script = _directives("redline-probe.service", "ExecStart")[0]
    assert script == "/home/ubuntu/redline/deploy/probe/redline-probe"
    assert os.access(ENGINE_ROOT / "deploy" / "probe" / "redline-probe", os.X_OK)
    assert "systemd-journal" in _directives("redline-probe.service", "SupplementaryGroups")
    assert _directives("redline-probe.timer", "OnCalendar") == ["*:0/10"]
