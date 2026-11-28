import json
import sys
from pathlib import Path

import pytest

from ai_usage_pace import __version__, cli
from ai_usage_pace.herdr import install_herdr_mod

SOURCE = Path(__file__).resolve().parents[1] / "mods" / "ai-usage"


@pytest.fixture
def install_paths(monkeypatch, tmp_path):
    home = tmp_path / "herdr"
    monkeypatch.setenv("HERDR_APP_HOME", str(home))
    executable = tmp_path / "tool"
    executable.touch(mode=0o755)
    command = tmp_path / "bin with 'spaces'" / "ai-usage"
    command.parent.mkdir()
    command.symlink_to(executable)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(command.relative_to(tmp_path)), "--install-herdr-mod"])
    return home / "mods" / "ai-usage", command


def test_cli_installs_mod(install_paths, capsys):
    target, command = install_paths
    cli.main()

    assert {path.name for path in target.iterdir()} == {"main.js", "mod.json", "icon.svg"}
    main = (target / "main.js").read_text().splitlines()
    assert main[0] == f"// Installed by ai-usage-pace {__version__}; do not edit."
    assert f"const COMMAND = {json.dumps(str(command))};" in main
    assert f"const STATE_DIR = {json.dumps(str(cli.STATE_DIR))};" in main
    for name in ("mod.json", "icon.svg"):
        assert (target / name).read_bytes() == (SOURCE / name).read_bytes()
    assert "README" in capsys.readouterr().out


def test_reinstall_overwrites_own_files_only(install_paths):
    target, _ = install_paths
    cli.main()
    main = target / "main.js"
    installed = main.read_bytes()
    main.write_text("// Installed by ai-usage-pace 0.0.1; do not edit.\nold")
    (target / "mod.json").write_text("old")
    (target / "icon.svg").write_text("old")
    extra = target / "jsconfig.json"
    extra.write_text("leave me")

    cli.main()

    assert main.read_bytes() == installed
    for name in ("mod.json", "icon.svg"):
        assert (target / name).read_bytes() == (SOURCE / name).read_bytes()
    assert extra.read_text() == "leave me"


@pytest.mark.parametrize("name", ["main.js", "mod.json", "icon.svg"])
def test_refuses_foreign_files(install_paths, capsys, name):
    target, _ = install_paths
    target.mkdir(parents=True)
    (target / name).write_text("foreign")

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert "not installed by ai-usage-pace" in capsys.readouterr().err
    assert set(target.iterdir()) == {target / name}
    assert (target / name).read_text() == "foreign"


def test_refuses_symlink_in_owned_install(install_paths, tmp_path, capsys):
    target, _ = install_paths
    cli.main()
    foreign = tmp_path / "foreign"
    foreign.write_text("foreign")
    icon = target / "icon.svg"
    icon.unlink()
    icon.symlink_to(foreign)

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert "refusing to overwrite" in capsys.readouterr().err
    assert icon.is_symlink()
    assert foreign.read_text() == "foreign"


@pytest.mark.parametrize(
    "main, name",
    [
        ("const STATE_DIR = null;\n", "COMMAND"),
        ("const COMMAND = null;\n", "STATE_DIR"),
        ("const COMMAND = null;\nconst STATE_DIR = null;\nconst STATE_DIR = null;\n", "STATE_DIR"),
    ],
)
def test_requires_one_of_each_placeholder(install_paths, tmp_path, main, name):
    target, _ = install_paths
    source = tmp_path / "mod-source"
    source.mkdir()
    (source / "main.js").write_text(main)

    with pytest.raises(ValueError, match=f"expected exactly one line 'const {name} = null;'"):
        install_herdr_mod(cli.STATE_DIR, source)

    assert not target.exists()
