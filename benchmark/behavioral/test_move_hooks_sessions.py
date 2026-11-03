"""Held-out behavioral tests: move-hooks-sessions."""
from cs238_common import assert_fresh_imports, assert_not_importable


def test_package_imports_fresh_in_any_order():
    # sessions imports models; models now needs default_hooks from sessions.
    assert_fresh_imports("requests", "requests.models", "requests.sessions")


def test_hooks_module_is_gone():
    assert_not_importable("requests.hooks")


def test_hooks_live_in_sessions():
    from requests import sessions

    assert sessions.default_hooks() == {"response": []}
    assert sessions.HOOKS == ["response"]
    assert sessions.dispatch_hook("response", {"response": lambda d: d[1:]}, "Data") == "ata"
    assert sessions.dispatch_hook("response", {"response": [lambda d: d[1:], lambda d: None]}, "Data") == "ata"
    assert sessions.dispatch_hook("response", None, "Data") == "Data"


class _FakeAdapter:
    def send(self, request, **kwargs):
        import io
        import requests
        r = requests.Response()
        r.status_code, r.request, r.url, r._content, r.raw = 200, request, request.url, b"", io.BytesIO(b"")
        return r

    def close(self):
        pass


def test_hooks_still_fire():
    import requests

    seen = []
    assert requests.Request("GET", "http://example.invalid/").hooks == {"response": []}
    assert requests.PreparedRequest().hooks == {"response": []}
    s = requests.Session()
    s.mount("http://", _FakeAdapter())
    s.get("http://example.invalid/", hooks={"response": lambda r, **kw: seen.append("request")})
    s.hooks["response"].append(lambda r, **kw: seen.append("session"))
    s.get("http://example.invalid/")   # (request hooks replace session hooks for an event)
    assert seen == ["request", "session"]
