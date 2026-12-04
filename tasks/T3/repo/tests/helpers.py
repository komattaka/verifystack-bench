import json
import os
import tempfile
from datetime import datetime

NOW = datetime(2026, 6, 1, 12, 0, 0)

VALID = {
    "version": 1,
    "keys": {
        "k-reader": {"scopes": ["reports:read"], "expires_at": "2099-01-01T00:00:00Z"},
        "k-admin": {"scopes": ["reports:read", "admin"]},
        "k-old": {"scopes": ["reports:read"], "expires_at": "2020-01-01T00:00:00Z"},
    },
    "protected": [
        {"prefix": "/v1/reports", "scope": "reports:read"},
        {"prefix": "/v1/admin", "scope": "admin"},
    ],
}


def write_config(directory, data, name="config.json"):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(data if isinstance(data, str) else json.dumps(data))
    return path


class TempDir:
    """Context manager yielding a fresh temporary directory path."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        return self._tmp.__enter__()

    def __exit__(self, *exc):
        return self._tmp.__exit__(*exc)
