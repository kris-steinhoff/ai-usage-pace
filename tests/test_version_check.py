import os
import subprocess
import sys
from pathlib import Path

import pytest


CHECK = Path(__file__).resolve().parents[1] / "scripts" / "check_version.py"


@pytest.mark.parametrize(
    "published, pushed, error",
    [
        ("0.2.0", "0.2.1", None),
        ("0.9.0", "0.10.0", None),
        ("0.2.0", "0.2.0", "must be greater"),
        ("0.2.0", "0.1.9", "must be greater"),
        ("0.2.0", "0.3.0rc1", "MAJOR.MINOR.PATCH"),
    ],
)
@pytest.mark.parametrize("via_hook", [True, False])
def test_checks_committed_versions(tmp_path, published, pushed, error, via_hook):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=tmp_path, text=True, stderr=subprocess.PIPE,
        ).strip()

    def commit(version):
        manifest.write_text(f'[project]\nversion = "{version}"\n')
        git("add", "pyproject.toml")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "core.hooksPath=/dev/null", "commit", "--allow-empty", "-m", "Set version")
        return git("rev-parse", "HEAD")

    git("init", "-b", "main")
    manifest = tmp_path / "pyproject.toml"
    before, after = commit(published), commit(pushed)
    manifest.write_text('[project]\nversion = "9.9.9"\n')

    command = [sys.executable, str(CHECK)]
    env = os.environ.copy()
    if via_hook:
        env.update(PRE_COMMIT_FROM_REF=before, PRE_COMMIT_TO_REF=after)
    else:
        command.extend(["--from-ref", before, "--to-ref", after])

    result = subprocess.run(command, cwd=tmp_path, text=True, capture_output=True, env=env)

    assert result.returncode == (1 if error else 0), result.stderr
    if error:
        assert error in result.stderr
