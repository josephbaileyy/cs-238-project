"""Held-out behavioral tests: add-log-parameter-select-proxy."""
import inspect
import warnings

import pytest

from cs238_common import assert_all_pass_log_true, assert_fresh_imports, spy

PROXIES = {"http": "http://p:1", "http://host": "http://host-p:2", "all://other": "http://all-p:3"}


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.utils", "requests.adapters")


@pytest.mark.parametrize("log", [False, True])
@pytest.mark.parametrize("url, expected", [
    ("http://host/x", "http://host-p:2"), ("http://else/x", "http://p:1"),
    ("https://other/x", "http://all-p:3"), ("https://else/x", None), ("file:///tmp", None),
])
def test_result_unchanged_by_log(url, expected, log):
    from requests.utils import select_proxy

    assert select_proxy(url, PROXIES, log=log) == expected


def test_log_defaults_to_false():
    from requests.utils import select_proxy

    assert inspect.signature(select_proxy).parameters["log"].default is False


def test_adapter_passes_log_true(monkeypatch):
    import requests
    import requests.adapters

    calls = spy(monkeypatch, requests.adapters, "select_proxy")
    adapter = requests.adapters.HTTPAdapter()
    prep = requests.Request("GET", "http://example.invalid/path").prepare()
    proxies = {"http": "http://proxy.invalid:3128"}
    assert adapter.request_url(prep, proxies) == "http://example.invalid/path"
    adapter.get_connection_with_tls_context(prep, True, proxies=proxies)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)   # get_connection is deprecated upstream
        adapter.get_connection(prep.url, proxies)
    assert_all_pass_log_true(calls, "HTTPAdapter.request_url / get_connection(_with_tls_context)")
    assert len(calls) == 3
