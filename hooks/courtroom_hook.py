"""Zero-dependency plugin hook & CLI wrapper using pure Python standard library."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from courtroom.guard_core import (  # noqa: E402
    _primary_block_reason,
    guard_cli_main,
    run_stdlib_hook_check,
)


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "--cli":
        return guard_cli_main(raw_argv[1:])

    parser = argparse.ArgumentParser(description="Courtroom zero-dependency lifecycle hook runner.")
    parser.add_argument("--event", required=True, choices=["pre-edit", "pre-bash", "post-edit", "stop"])
    parser.add_argument("--docket", default=".courtroom_data/docket.json")
    parser.add_argument("--file", default=None)
    parser.add_argument("--command", default="")
    parser.add_argument("--repo-root", default=None)
    parser.add_argument(
        "--format",
        dest="output_format",
        default="raw",
        choices=["raw", "antigravity", "claude-code", "codex", "cursor"],
    )
    parser.add_argument("--stdin", dest="read_stdin", action="store_true")
    args = parser.parse_args(raw_argv)

    stdin_text = sys.stdin.read() if args.read_stdin else None
    code, payload = run_stdlib_hook_check(
        event=args.event,
        docket_path=args.docket,
        file_path=args.file,
        command=args.command,
        stdin_payload=stdin_text,
        output_format=args.output_format,
        repo_root=args.repo_root,
    )
    if code != 0:
        msg = _primary_block_reason(payload, "Blocked by Courtroom guardrail.")
        print(f"Courtroom [{args.event}]: {msg}", file=sys.stderr)
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
