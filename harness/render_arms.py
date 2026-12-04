#!/usr/bin/env python3
"""Fill the `{{PLACEHOLDER}}` fields of an arms template from a local, untracked config.

The committed `arms.pilot.json` names no model: model names, effort, the per-trial budget and the
verifystack checkout path live in `harness/pilot.local.json` (git-ignored; copy
`pilot.local.example.json`). This writes the resolved arms file that `run_replay.py --arms` reads.

    python3 harness/render_arms.py --template harness/arms.pilot.json \\
        --local harness/pilot.local.json --out harness/arms.pilot.local.json

A placeholder without a value, a value still written as `<fill in ...>`, an unused local key, and a value
with characters outside `[A-Za-z0-9._:/@+=-]` (it ends up inside a shell command) are all refused.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

PLACEHOLDER = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
SAFE_VALUE = re.compile(r"^[A-Za-z0-9._:/@+=-]+$")


def _collect(node: Any, found: Set[str]) -> None:
    if isinstance(node, str):
        found.update(PLACEHOLDER.findall(node))
    elif isinstance(node, list):
        for item in node:
            _collect(item, found)
    elif isinstance(node, dict):
        for item in node.values():
            _collect(item, found)


def _fill(node: Any, values: Dict[str, str]) -> Any:
    if isinstance(node, str):
        return PLACEHOLDER.sub(lambda m: values[m.group(1)], node)
    if isinstance(node, list):
        return [_fill(i, values) for i in node]
    if isinstance(node, dict):
        return {k: _fill(v, values) for k, v in node.items()}
    return node


def render(template: Any, local: Dict[str, Any]) -> Any:
    needed: Set[str] = set()
    _collect(template, needed)
    missing = sorted(needed - set(local))
    if missing:
        raise ValueError(f"local config has no value for {missing}")
    unused = sorted(set(local) - needed)
    if unused:
        raise ValueError(f"local config has unused keys {unused}")
    values: Dict[str, str] = {}
    for key in sorted(needed):
        value = local[key]
        if not isinstance(value, str) or not value or value.startswith("<"):
            raise ValueError(f"{key} is not filled in")
        if not SAFE_VALUE.match(value):
            raise ValueError(f"{key} has characters outside [A-Za-z0-9._:/@+=-]: {value!r}")
        values[key] = value
    return _fill(template, values)


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Render an arms template from a local config")
    p.add_argument("--template", type=Path, required=True)
    p.add_argument("--local", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        template = json.loads(args.template.read_text(encoding="utf-8"))
        local = json.loads(args.local.read_text(encoding="utf-8"))
        if not isinstance(local, dict):
            raise ValueError("local config must be a JSON object")
        rendered = render(template, local)
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"render_arms: {exc}\n")
        return 2
    args.out.write_text(json.dumps(rendered, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
