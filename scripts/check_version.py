"""Compare the project versions in two committed trees before a push."""

import argparse
import os
import re
import subprocess
import sys
import tomllib


def version_at(ref: str) -> tuple[int, ...]:
    result = subprocess.run(
        ["git", "show", "--end-of-options", f"{ref}:pyproject.toml"], capture_output=True, text=True,
    )
    if result.returncode:
        raise ValueError(f"cannot read committed pyproject.toml at {ref}")
    try:
        version = tomllib.loads(result.stdout)["project"]["version"]
    except (KeyError, TypeError, tomllib.TOMLDecodeError):
        raise ValueError(f"missing or invalid [project].version at {ref}") from None
    if not isinstance(version, str) or not re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", version):
        raise ValueError(f"[project].version at {ref} must have the form MAJOR.MINOR.PATCH")
    return tuple(map(int, version.split(".")))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-ref", default=os.environ.get("PRE_COMMIT_FROM_REF"))
    parser.add_argument("--to-ref", default=os.environ.get("PRE_COMMIT_TO_REF"))
    args = parser.parse_args()
    if not args.from_ref or not args.to_ref:
        parser.error("specify --from-ref and --to-ref")
    try:
        before, after = version_at(args.from_ref), version_at(args.to_ref)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    if after <= before:
        old, new = (".".join(map(str, value)) for value in (before, after))
        print(f"Version {new} must be greater than the published version {old}.", file=sys.stderr)
        print("Bump [project].version in pyproject.toml, run uv lock, and commit both files.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
