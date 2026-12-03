"""Minimal stand-in for requests (only what the connector uses), for local tests."""
class RequestException(Exception):
    pass
class Session:
    def get(self, *a, **k):
        raise RequestException("no network in tests")
