"""Shared helpers for the judge harness: JSON Lines I/O, a small JSON Schema checker, hashing.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

JUDGE_DIR = Path(__file__).resolve().parent
BENCH_ROOT = JUDGE_DIR.parent.parent
DEFAULT_SCHEMA_PATH = JUDGE_DIR / "schemas" / "judge.schema.json"
DEFAULT_RUBRIC_PATH = JUDGE_DIR / "rubric.md"


def dumps(obj: Any) -> str:
    """Canonical one-line JSON: sorted keys, no ASCII escaping. Same input, same bytes."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for lineno, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"{path}:{lineno}: not valid JSON ({exc})") from exc
        if not isinstance(rec, dict):
            raise ValueError(f"{path}:{lineno}: record is not an object")
        records.append(rec)
    return records


def append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(dumps(record) + "\n")


def write_jsonl(path: Path, records: Iterable[Dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(dumps(rec) + "\n")


TrialKey = Tuple[str, str, int]  # (arm, task, trial)


def index_results(records: List[Dict[str, Any]]) -> Dict[TrialKey, Dict[str, Any]]:
    """Index run_replay results by (arm, task, trial). A duplicate key is refused (fail closed)."""
    index: Dict[TrialKey, Dict[str, Any]] = {}
    for rec in records:
        arm, task, trial = rec.get("arm"), rec.get("task"), rec.get("trial")
        if not isinstance(arm, str) or not isinstance(task, str) or isinstance(trial, bool) or not isinstance(trial, int):
            raise ValueError("results record needs string 'arm', string 'task' and integer 'trial'")
        key = (arm, task, trial)
        if key in index:
            raise ValueError(f"duplicate results record for arm={arm} task={task} trial={trial}")
        index[key] = rec
    return index


# ---- JSON Schema (the subset the judge schema uses)


def _type_ok(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    return False


def validate(instance: Any, schema: Dict[str, Any], path: str = "$") -> List[str]:
    """Return a list of violations (empty when valid).

    Supports type, enum, const, properties, required, additionalProperties (false only), items,
    minItems, maxItems, minLength, maxLength, minimum and maximum. Anything else in a schema is
    ignored, so keep the judge schema inside this subset.
    """
    errors: List[str] = []
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
        return errors
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(instance, n) for n in names):
            errors.append(f"{path}: expected type {'|'.join(names)}, got {type(instance).__name__}")
            return errors
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} is not one of {schema['enum']}")
    if isinstance(instance, str):
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']} characters ({len(instance)})")
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']} characters")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: above maximum {schema['maximum']}")
    if isinstance(instance, list):
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "items" in schema:
            for i, item in enumerate(instance):
                errors.extend(validate(item, schema["items"], f"{path}[{i}]"))
    if isinstance(instance, dict):
        props = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: missing required property '{name}'")
        if schema.get("additionalProperties") is False:
            for name in sorted(set(instance) - set(props)):
                errors.append(f"{path}: unexpected property '{name}'")
        for name, sub in props.items():
            if name in instance:
                errors.extend(validate(instance[name], sub, f"{path}.{name}"))
    return errors


def load_schema(path: Optional[Path] = None) -> Dict[str, Any]:
    schema = json.loads(Path(path or DEFAULT_SCHEMA_PATH).read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise ValueError("judge schema must be a JSON object")
    return schema


def strip_schema_meta(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Copy of a schema without $schema/$id: the Claude Code CLI rejects the draft 2020-12 $schema."""
    return {k: v for k, v in schema.items() if k not in ("$schema", "$id")}
