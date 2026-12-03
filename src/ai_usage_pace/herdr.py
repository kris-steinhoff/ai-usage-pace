"""Install the Herdr mod that ships with the command."""

import json
import os
import re
import shutil
import sys
import tempfile
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

from ai_usage_pace import __version__

MOD_FILES = ("main.js", "mod.json", "icon.svg")
MOD_ID = "ai-usage-pace"
OWNER_LINE = "// Installed by ai-usage-pace {}; do not edit."
OWNER_PATTERN = re.compile(re.escape(OWNER_LINE).replace(r"\{\}", r"\S+"))


def _mod_source() -> Traversable:
    bundled = files("ai_usage_pace").joinpath("herdr_mod")
    if bundled.is_dir():
        return bundled
    # Editable installs don't have the wheel's bundled resources.
    return Path(__file__).resolve().parents[2] / "mods" / MOD_ID


def _command_path() -> str:
    # Keep the invoking symlink, which can survive upgrades to the tool.
    invoked = os.path.abspath(sys.argv[0])
    if Path(invoked).is_file() and os.access(invoked, os.X_OK):
        return invoked
    if found := shutil.which("ai-usage-pace"):
        return os.path.abspath(found)
    raise ValueError("could not find the ai-usage-pace executable")


def _fill_main_js(source: str, command: str, state_dir: Path) -> bytes:
    lines = source.split("\n")
    for name, value in (("COMMAND", command), ("STATE_DIR", str(state_dir.absolute()))):
        placeholder = f"const {name} = null;"
        if lines.count(placeholder) != 1:
            raise ValueError(f"expected exactly one line {placeholder!r} in the bundled main.js")
        lines[lines.index(placeholder)] = f"const {name} = {json.dumps(value)};"
    lines.insert(0, OWNER_LINE.format(__version__))
    return "\n".join(lines).encode("utf-8")


def _check_destination(target: Path) -> None:
    if target.is_symlink():
        raise ValueError(f"refusing to install into a symlink: {target}")
    for name in MOD_FILES:
        path = target / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"refusing to overwrite a non-regular file: {path}")

    main = target / "main.js"
    if main.exists():
        with main.open(encoding="utf-8", errors="replace") as f:
            if OWNER_PATTERN.fullmatch(f.readline().rstrip("\n")):
                return
        foreign = main
    else:
        # Without the marker there is no evidence that any of the files are ours.
        foreign = next((target / name for name in MOD_FILES[1:] if (target / name).exists()), None)
    if foreign is not None:
        raise ValueError(f"refusing to overwrite {foreign}: not installed by ai-usage-pace")


def _write_atomic(path: Path, content: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def install_herdr_mod(state_dir: Path, source: Traversable | None = None) -> Path:
    """Install the bundled files and return the mod's destination."""
    home = Path(os.environ.get("HERDR_APP_HOME") or Path.home() / ".config" / "herdr-app")
    target = home / "mods" / MOD_ID
    _check_destination(target)

    if source is None:
        source = _mod_source()
    content = {
        "main.js": _fill_main_js(source.joinpath("main.js").read_text(encoding="utf-8"), _command_path(), state_dir),
        "mod.json": source.joinpath("mod.json").read_bytes(),
        "icon.svg": source.joinpath("icon.svg").read_bytes(),
    }
    target.mkdir(parents=True, exist_ok=True)
    for name, data in content.items():
        _write_atomic(target / name, data)
    return target
