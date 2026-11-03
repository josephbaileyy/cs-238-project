"""Held-out behavioral tests: add-log-parameter-get-encoding-from-headers."""
import inspect
import io

import pytest

from cs238_common import assert_all_pass_log_true, assert_fresh_imports, spy

CASES = [
    ({}, None),
    ({"content-type": "text/html; charset=koi8-r"}, "koi8-r"),
    ({"content-type": "text/plain"}, "ISO-8859-1"),
    ({"content-type": "application/json"}, "utf-8"),
    ({"content-type": "image/png"}, None),
]


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.utils", "requests.adapters")


@pytest.mark.parametrize("log", [False, True])
@pytest.mark.parametrize("headers, expected", CASES)
def test_result_unchanged_by_log(headers, expected, log):
    from requests.structures import CaseInsensitiveDict
    from requests.utils import get_encoding_from_headers

    assert get_encoding_from_headers(CaseInsensitiveDict(headers), log=log) == expected


def test_log_defaults_to_false():
    from requests.utils import get_encoding_from_headers

    assert inspect.signature(get_encoding_from_headers).parameters["log"].default is False


def test_adapter_passes_log_true(monkeypatch):
    import requests
    import requests.adapters
    import urllib3

    calls = spy(monkeypatch, requests.adapters, "get_encoding_from_headers")
    prep = requests.Request("GET", "http://example.invalid/").prepare()
    raw = urllib3.HTTPResponse(body=io.BytesIO(b"x"), headers={"Content-Type": "text/plain; charset=koi8-r"},
                               status=200, preload_content=False)
    response = requests.adapters.HTTPAdapter().build_response(prep, raw)
    assert response.encoding == "koi8-r"
    assert_all_pass_log_true(calls, "HTTPAdapter.build_response")
