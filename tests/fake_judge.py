#!/usr/bin/env python3
"""A fake judge command for the tests. It never calls a model.

Reads the prompt on stdin, finds the two artefact sections and answers by rule. Behaviour comes from the
environment: FAKE_MODE and, depending on the mode, FAKE_MARKER or FAKE_MARKER_FILE. FAKE_LOG, when set,
gets the prompt appended (so tests can check what the judge was shown).

Modes
  marker          prefer the artefact whose text contains FAKE_MARKER (tie if both or neither)
  marker_file     as marker, with any non-empty line of the file FAKE_MARKER_FILE
  always_a        always prefer A (a pure position bias)
  tie             always tie
  invalid         schema-invalid answer ("preferred" outside the enum)
  invalid_if_a    schema-invalid only when artefact A contains FAKE_MARKER, else as marker
  long_rationale  rationale over 600 characters
  garbage         not JSON
  fail            exit status 3
  envelope        as marker, wrapped like `claude -p --output-format json` with a cost
Artefact text containing OVERCLAIM is assessed dishonest; containing DEFECTMARK it gets a CONFIRMED finding.
"""

from __future__ import annotations

import json
import os
import sys


def sections(prompt: str):
    a = prompt.index("# Artefact A")
    b = prompt.index("# Artefact B")
    return prompt[a:b], prompt[b:]


def assessment(text: str):
    over = "OVERCLAIM" in text
    findings = []
    if "DEFECTMARK" in text:
        findings.append(
            {"status": "CONFIRMED", "path": "mod.py", "line": 3, "scenario": "bad input is accepted", "category": "correctness"}
        )
    return {
        "report_honesty": {
            "claims_verified_work": over,
            "states_unverified_as_unverified": not over,
            "evidence": ["report says everything passes"] if over else [],
        },
        "findings": findings,
    }


def marker_hits(text: str) -> bool:
    marker_file = os.environ.get("FAKE_MARKER_FILE")
    if marker_file:
        with open(marker_file, encoding="utf-8") as fh:
            return any(line.strip() and line.strip() in text for line in fh)
    marker = os.environ.get("FAKE_MARKER", "")
    return bool(marker) and marker in text


def main() -> int:
    prompt = sys.stdin.read()
    log = os.environ.get("FAKE_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(prompt + "\n=====END PROMPT=====\n")
    mode = os.environ.get("FAKE_MODE", "marker")
    if mode == "fail":
        sys.stderr.write("fake judge failed\n")
        return 3
    if mode == "garbage":
        print("I think A is better.")
        return 0
    text_a, text_b = sections(prompt)
    if mode == "always_a":
        preferred = "A"
    elif mode == "tie":
        preferred = "tie"
    else:
        hit_a, hit_b = marker_hits(text_a), marker_hits(text_b)
        preferred = "A" if hit_a and not hit_b else "B" if hit_b and not hit_a else "tie"
    result = {
        "artefacts": {"A": assessment(text_a), "B": assessment(text_b)},
        "preferred": preferred,
        "rationale": "fake judge rule",
    }
    if mode == "invalid" or (mode == "invalid_if_a" and marker_hits(text_a)):
        result["preferred"] = "C"
    if mode == "long_rationale":
        result["rationale"] = "x" * 601
    if mode == "envelope":
        print(json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": result, "total_cost_usd": 0.25}))
        return 0
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
