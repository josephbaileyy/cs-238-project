"""Held-out behavioral tests: rename-lookup-dict-dict-lookup."""
from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.structures", "requests.status_codes")


def test_renamed_class():
    import requests.structures as s

    assert hasattr(s, "DictLookup") and not hasattr(s, "LookupDict")
    d = s.DictLookup("test")
    d.bad_gateway = 502
    assert d["bad_gateway"] == 502 and d.get("missing") is None and d["missing"] is None
    assert repr(d) == "<lookup 'test'>"


def test_status_codes_use_it():
    import requests
    from requests.structures import DictLookup

    assert isinstance(requests.codes, DictLookup)
    assert requests.codes.ok == 200 and requests.codes["not_found"] == 404 and requests.codes.teapot == 418
