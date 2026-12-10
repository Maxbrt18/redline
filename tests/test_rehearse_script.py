"""`deploy/rehearse`: its arguments. The rehearsal itself needs Docker and a production
host; it is exercised there, before each release."""

import shutil
import subprocess

import pytest
from conftest import ENGINE_ROOT

SCRIPT = ENGINE_ROOT / "deploy" / "rehearse"

pytestmark = pytest.mark.skipif(not shutil.which("bash"), reason="bash is needed")


@pytest.mark.parametrize("args", [[], ["--declarations"], ["a", "b"], ["--unknown"]])
def test_a_rehearsal_without_one_ref_prints_its_usage(args):
    done = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True,
                          timeout=30, check=False)
    assert done.returncode == 2
    assert done.stderr.startswith("deploy/rehearse <ref>")
