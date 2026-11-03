"""Held-out behavioral tests: add-log-parameter-resolve-proxies."""
import inspect

import pytest

from cs238_common import assert_all_pass_log_true, assert_fresh_imports, spy


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.utils", "requests.sessions")


@pytest.mark.parametrize("log", [False, True])
def test_result_unchanged_by_log(log, monkeypatch):
    import requests
    from requests.utils import resolve_proxies

    monkeypatch.setenv("HTTP_PROXY", "http://env-proxy:3128")
    req = requests.Request("GET", "http://example.invalid/").prepare()
    given = {"https": "http://given:1"}
    assert resolve_proxies(req, given, trust_env=False, log=log) == given
    assert resolve_proxies(req, given, True, log=log) == {"https": "http://given:1", "http": "http://env-proxy:3128"}


def test_log_defaults_to_false():
    from requests.utils import resolve_proxies

    assert inspect.signature(resolve_proxies).parameters["log"].default is False


class _FakeAdapter:
    def send(self, request, **kwargs):
        import io
        import requests
        r = requests.Response()
        r.status_code, r.request, r.url, r._content, r.raw = 200, request, request.url, b"", io.BytesIO(b"")
        return r

    def close(self):
        pass


def test_session_passes_log_true(monkeypatch):
    import requests
    import requests.sessions

    calls = spy(monkeypatch, requests.sessions, "resolve_proxies")
    s = requests.Session()
    s.mount("http://", _FakeAdapter())
    prep = s.prepare_request(requests.Request("GET", "http://example.invalid/"))
    s.send(prep)                                  # Session.send resolves proxies
    s.rebuild_proxies(prep, {})                   # SessionRedirectMixin.rebuild_proxies
    assert_all_pass_log_true(calls, "Session.send / rebuild_proxies")
    assert len(calls) >= 2
