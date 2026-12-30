"""Checks on the release workflow's own shell scripts.

The Python tests never see these scripts, and they have broken releases:

* v0.0.3: the AppImage smoke test ran `timeout "$APP"` without "./", so the
  file was looked up in PATH and never executed.
* v0.0.6: when the installed-wheel step was inserted in 0.0.5, the lines
  that followed the insertion point in the previous step slid to the end of
  the new one, after `cd /tmp`. They looked for dist/, which is not in /tmp,
  and publish-pypi failed after every other job had passed.

The rule these tests enforce: a step that leaves the checkout does so in a
subshell, and nothing after a bare `cd` refers to dist/.
"""

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "build.yml"


def _steps():
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for job_name, job in data["jobs"].items():
        for step in job.get("steps", []):
            if "run" in step:
                yield f"{job_name} / {step.get('name', '?')}", step["run"]


def dist_after_bare_cd(script: str) -> list:
    """Lines that refer to dist/ after a `cd` outside any subshell."""
    depth, moved, offenders = 0, False, []
    for number, raw in enumerate(script.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line == "(":
            depth += 1
            continue
        if line == ")":
            depth = max(0, depth - 1)
            continue
        if depth == 0 and re.match(r"cd\s+(?!\$GITHUB_WORKSPACE)", line):
            moved = True
            continue
        if moved and re.search(r"""\bdist\b(?![-_])""", line):
            offenders.append(f"line {number}: {raw.strip()}")
    return offenders


def test_no_step_refers_to_dist_after_leaving_the_checkout():
    problems = []
    for where, script in _steps():
        for offence in dist_after_bare_cd(script):
            problems.append(f"{where}: {offence}")
    assert not problems, "\n".join(problems)


def test_the_check_catches_the_0_0_6_failure():
    """The exact shape that broke publish-pypi in v0.0.6."""
    broken = ("python -m venv /tmp/wheel-check\n"
              "/tmp/wheel-check/bin/pip install -q dist/*.whl\n"
              "cd /tmp\n"
              "/tmp/wheel-check/bin/ky --version\n"
              "python - <<'PY'\n"
              "wheel = next(f for f in os.listdir(\"dist\"))\n"
              "PY\n")
    assert dist_after_bare_cd(broken), "the v0.0.6 failure must be caught"


def test_a_subshell_cd_is_allowed():
    fixed = ("/tmp/wheel-check/bin/pip install -q dist/*.whl\n"
             "(\n"
             "  cd /tmp\n"
             "  /tmp/wheel-check/bin/ky --version\n"
             ")\n"
             "ls dist\n")
    assert dist_after_bare_cd(fixed) == []


def test_top_level_wheel_check_lives_in_verify():
    for where, script in _steps():
        if "top-level entries" in script:
            assert where.endswith("Verify the distribution"), where


def test_appimage_is_run_with_a_path():
    """v0.0.3: `timeout "$APP"` looked the file up in PATH."""
    for where, script in _steps():
        for line in script.splitlines():
            if "timeout" in line and "$APP" in line:
                assert '"./$APP"' in line, f"{where}: {line.strip()}"


# --- a Mac that is not to be had --------------------------------------------------
def _jobs():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _waits_for(jobs, name):
    needs = jobs[name].get("needs", [])
    needs = [needs] if isinstance(needs, str) else needs
    return set(needs).union(*(_waits_for(jobs, n) for n in needs))


def test_nothing_that_is_published_waits_for_a_mac():
    """The first run of v0.1.9 published nothing, for want of a Mac."""
    jobs = _jobs()
    macs = {n for n, j in jobs.items() if "macos" in str(j["runs-on"])}
    assert macs == {"build-macos", "build-macos-arm"}
    assert "macos" not in str(jobs["tests"]["strategy"])
    for name in ("build-windows", "build-linux-appimage", "publish-pypi",
                 "release"):
        assert not _waits_for(jobs, name) & macs, name


def test_a_busy_mac_does_not_turn_the_run_red():
    """v0.2.0: everything published, and the run was marked as failed."""
    jobs = _jobs()
    for name in ("build-macos", "build-macos-arm"):
        assert jobs[name]["continue-on-error"] is True
        assert "release" in jobs[name]["needs"]
        assert set(jobs[name]["outputs"]) == {"started", "finished"}
        ids = [s.get("id") for s in jobs[name]["steps"]]
        assert ids[0] == "started" and ids[-1] == "finished"


@pytest.mark.parametrize("arm, intel, code", [
    (("true", "true"), ("true", "true"), 0),
    (("", ""), ("", ""), 0),                    # none was free
    (("", ""), ("true", "true"), 0),
    (("true", ""), ("true", "true"), 1),        # it ran, and it broke
    (("", ""), ("true", ""), 1)])
def test_a_mac_that_ran_and_failed_is_still_an_error(arm, intel, code):
    import shutil
    import subprocess
    import sys
    if sys.platform == "win32" or not shutil.which("bash"):
        pytest.skip("the step runs in bash on Linux")
    script = _jobs()["macos-check"]["steps"][0]["run"]
    done = subprocess.run(
        ["bash", "-e", "-c", script], capture_output=True, text=True,
        env={"ARM_STARTED": arm[0], "ARM_FINISHED": arm[1],
             "INTEL_STARTED": intel[0], "INTEL_FINISHED": intel[1],
             "PATH": "/usr/bin:/bin"})
    assert done.returncode == code, done.stdout
