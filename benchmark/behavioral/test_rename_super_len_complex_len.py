"""Held-out behavioral tests: rename-super-len-complex-len."""
import io

from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.utils", "requests.models")


def test_renamed_function():
    import requests.utils as u

    assert hasattr(u, "complex_len") and not hasattr(u, "super_len")
    assert u.complex_len("Test") == 4 and u.complex_len(b"abc") == 3 and u.complex_len(object()) == 0
    f = io.BytesIO(b"hello")
    f.read(2)
    assert u.complex_len(f) == 3


def test_models_use_it():
    import requests

    prep = requests.Request("POST", "http://example.invalid/", data=io.BytesIO(b"12345")).prepare()
    assert prep.headers["Content-Length"] == "5"
    prep = requests.Request("POST", "http://example.invalid/", data="abc").prepare()
    assert prep.headers["Content-Length"] == "3"
