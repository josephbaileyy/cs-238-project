"""Held-out behavioral tests: combine-internal-utils-utils."""
from cs238_common import assert_fresh_imports, assert_not_importable


def test_package_imports_fresh_in_any_order():
    # Each in its own interpreter: merging into utils.py creates a utils <-> cookies cycle.
    assert_fresh_imports("requests", "requests.utils", "requests.cookies", "requests.auth",
                         "requests.models", "requests.sessions")


def test_internal_utils_module_is_gone():
    assert_not_importable("requests._internal_utils")


def test_moved_names_live_in_utils():
    import requests.utils as u

    assert u.to_native_string(b"abc") == "abc" and u.to_native_string("abc") == "abc"
    assert u.unicode_is_ascii("abc") is True and u.unicode_is_ascii("é") is False
    assert set(u.HEADER_VALIDATORS) == {bytes, str}
    assert u._HEADER_VALIDATORS_STR[0].match("Content-Type")
    assert not u._HEADER_VALIDATORS_BYTE[0].match(b"Bad:Name")


def test_callers_still_work():
    import pytest
    import requests
    from requests.auth import _basic_auth_str
    from requests.exceptions import InvalidHeader

    assert _basic_auth_str("user", "pass") == "Basic dXNlcjpwYXNz"
    prep = requests.Request("get", "http://example.invalid/", headers={b"X-A": "1"}).prepare()
    assert prep.method == "GET" and "X-A" in prep.headers
    assert requests.Request("GET", "http://éxample.com/").prepare().url == "http://xn--xample-9ua.com/"
    with pytest.raises(InvalidHeader):
        requests.Request("GET", "http://example.invalid/", headers={"Bad:Name": "x"}).prepare()
