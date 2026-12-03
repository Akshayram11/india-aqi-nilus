"""Minimal stand-in for the nilus package (only what the connector uses), for local tests."""
class CustomSource:
    pass

def resource(*a, **k):
    def deco(f):
        return f
    return deco

def source(f):
    return f
