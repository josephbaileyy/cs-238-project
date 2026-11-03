"""Held-out behavioral tests: new-cookie-utils-class."""
import inspect

from cs238_common import assert_fresh_imports

NAMES = ["extract_cookies_to_jar", "get_cookie_header", "remove_cookie_by_name", "cookiejar_from_dict",
         "merge_cookies", "_copy_cookie_jar", "create_cookie", "morsel_to_cookie"]


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.cookies", "requests.utils", "requests.sessions")


def test_functions_are_callable_on_the_class():
    from requests.cookies import CookieUtils

    for name in NAMES:
        assert callable(getattr(CookieUtils, name)), name
        assert isinstance(inspect.getattr_static(CookieUtils, name), (staticmethod, classmethod)), \
            f"CookieUtils.{name} must be callable without an instance"


def test_cookie_functions_behave():
    from http.cookies import Morsel

    import requests
    from requests.cookies import CookieUtils as C, RequestsCookieJar

    jar = C.cookiejar_from_dict({"a": "1", "b": "2"})
    assert isinstance(jar, RequestsCookieJar) and jar.get_dict() == {"a": "1", "b": "2"}
    merged = C.merge_cookies(C.cookiejar_from_dict({"a": "1"}), {"c": "3"})
    assert merged.get_dict() == {"a": "1", "c": "3"}
    copy = C._copy_cookie_jar(jar)
    assert copy is not jar and copy.get_dict() == jar.get_dict()
    C.remove_cookie_by_name(jar, "a")
    assert jar.get_dict() == {"b": "2"}
    c = C.create_cookie("n", "v", domain="example.invalid")
    assert (c.name, c.value, c.domain) == ("n", "v", "example.invalid")
    m = Morsel()
    m.set("m", "mv", "mv")
    m["max-age"] = "100"
    assert C.morsel_to_cookie(m).value == "mv"
    prep = requests.Request("GET", "http://example.invalid/").prepare()
    assert C.get_cookie_header(C.cookiejar_from_dict({"x": "y"}), prep) == "x=y"
    assert C.extract_cookies_to_jar(jar, prep, object()) is None  # no original response: no-op


def test_callers_still_work():
    import requests
    from requests.utils import add_dict_to_cookiejar

    jar = requests.cookies.RequestsCookieJar()
    jar.set("k", "v")
    del jar["k"]
    assert jar.get_dict() == {}
    assert add_dict_to_cookiejar(jar, {"z": "1"}).get_dict() == {"z": "1"}
    s = requests.Session()
    s.cookies.set("s", "1")
    prep = s.prepare_request(requests.Request("GET", "http://example.invalid/", cookies={"r": "2"}))
    assert sorted(prep.headers["Cookie"].split("; ")) == ["r=2", "s=1"]
