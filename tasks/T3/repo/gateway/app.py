"""The gateway: authorizes a request, then (in production) forwards it upstream."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from .auth import Request, authorize
from .config import load_config

log = logging.getLogger("gateway")


@dataclass(frozen=True)
class Response:
    status: int
    body: Dict[str, Any] = field(default_factory=dict)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Gateway:
    def __init__(self, config_path: str, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.config_path = config_path
        self._clock = clock or _utc_now

    def handle(self, request: Request) -> Response:
        try:
            config = load_config(self.config_path)
            decision = authorize(request, config, self._clock())
        except Exception:  # last resort: never let an exception escape to the server loop
            log.exception("gateway failed to handle %s %s", request.method, request.path)
            return Response(500, {"error": "internal_error"})
        if not decision.allowed:
            return Response(decision.status, {"error": decision.reason})
        # In production the request is forwarded to the upstream service here.
        return Response(200, {"ok": True, "path": request.path})
