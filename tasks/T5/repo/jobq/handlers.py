"""Job handlers, looked up by job name."""

from __future__ import annotations

from typing import Any, Callable, Dict


def echo(payload: Dict[str, Any]) -> None:
    print("echo %s" % payload)


def boom(payload: Dict[str, Any]) -> None:
    raise RuntimeError(payload.get("message", "boom"))


HANDLERS: Dict[str, Callable[[Dict[str, Any]], None]] = {"echo": echo, "boom": boom}
