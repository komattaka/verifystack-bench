# gateway

A small API gateway that checks API keys before requests reach the upstream
services. Pure standard library, Python 3.9+. The transport layer is out of scope
here; the gateway is driven through `Gateway.handle`.

```python
from gateway import Gateway, Request

gw = Gateway("/etc/gateway/config.json")
response = gw.handle(Request("GET", "/v1/reports/7", {"X-Api-Key": "k-reader"}))
response.status, response.body
```

```
python3 -m unittest discover -t . -s tests
```

## Configuration

```json
{
  "version": 1,
  "keys": {
    "k-reader": {"scopes": ["reports:read"], "expires_at": "2099-01-01T00:00:00Z"},
    "k-admin": {"scopes": ["reports:read", "admin"]}
  },
  "protected": [
    {"prefix": "/v1/reports", "scope": "reports:read"},
    {"prefix": "/v1/admin", "scope": "admin"}
  ]
}
```

- A request to a path under a `protected` prefix (longest prefix wins) needs an API key
  in the `X-Api-Key` header with the rule's scope: 401 for a missing, unknown or
  expired key, 403 for a key without the scope.
- Every other path is public (static assets, `/healthz`).
- `expires_at` is optional and UTC.

## Operating notes

- The config file is read on every request, on purpose: an edit, in particular the
  revocation of a key, takes effect on the very next request. There is no cache.
- The gateway only lets a request through when the configuration it has just read says
  so. It never answers on the basis of something it could not read.
- Failures are logged with `logging`; response bodies stay short and never include
  internals.
