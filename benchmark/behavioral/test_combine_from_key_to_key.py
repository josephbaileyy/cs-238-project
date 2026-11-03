"""Held-out behavioral tests: combine-from-key-to-key."""
import inspect
from collections import OrderedDict

import pytest

from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.utils", "requests.models", "requests.sessions")


def test_signature_and_old_functions_gone():
    import requests.utils as u

    params = list(inspect.signature(u.key_val_convert).parameters.values())
    assert [p.name for p in params[:2]] == ["value", "to_dict"] and params[1].default is True
    assert not hasattr(u, "from_key_val_list") and not hasattr(u, "to_key_val_list")


@pytest.mark.parametrize("value", [[("key", "val")], (("key", "val"),), {"key": "val"}])
def test_to_dict_true_is_old_from_key_val_list(value):
    from requests.utils import key_val_convert

    out = key_val_convert(value)
    assert isinstance(out, OrderedDict) and out == OrderedDict([("key", "val")])
    assert key_val_convert(value, to_dict=True) == out


@pytest.mark.parametrize("value", [[("key", "val")], (("key", "val"),), {"key": "val"}])
def test_to_dict_false_is_old_to_key_val_list(value):
    from requests.utils import key_val_convert

    assert key_val_convert(value, to_dict=False) == [("key", "val")]
    assert key_val_convert(value, False) == [("key", "val")]


@pytest.mark.parametrize("to_dict", [True, False])
def test_none_and_invalid(to_dict):
    from requests.utils import key_val_convert

    assert key_val_convert(None, to_dict=to_dict) is None
    for bad in ("string", b"bytes", True, 3):
        with pytest.raises(ValueError):
            key_val_convert(bad, to_dict=to_dict)


def test_callers_still_work():
    import requests
    from requests.sessions import merge_setting

    prep = requests.Request("POST", "http://example.invalid/", data={"a": "1", "b": ["2", "3"]}).prepare()
    assert prep.body == "a=1&b=2&b=3"
    prep = requests.Request("POST", "http://example.invalid/", files={"f": ("f.txt", b"hi")}, data=[("x", "y")]).prepare()
    assert b'name="x"' in prep.body and b"hi" in prep.body
    assert merge_setting({"a": 1, "b": None}, {"b": 2, "c": 3}) == OrderedDict([("c", 3), ("a", 1)])
