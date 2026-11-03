"""Held-out behavioral tests: split-warnings-exceptions."""
import warnings

from cs238_common import assert_fresh_imports, fresh_python


def test_package_imports_fresh():
    assert_fresh_imports("requests", "requests.warnings", "requests.utils", "requests.exceptions")


def test_stdlib_warnings_not_shadowed():
    # A module named requests/warnings.py must not break the standard library's warnings,
    # either for requests' own __init__ (which calls warnings.simplefilter) or for users.
    proc = fresh_python("import requests, warnings, requests.warnings as rw; "
                        "warnings.simplefilter('ignore'); assert hasattr(warnings, 'catch_warnings'); "
                        "assert rw.__name__ == 'requests.warnings'")
    assert proc.returncode == 0, proc.stderr[-3000:]


def test_warning_classes_moved():
    import requests
    import requests.warnings as rw

    assert issubclass(rw.RequestsWarning, Warning)
    assert issubclass(rw.FileModeWarning, rw.RequestsWarning) and issubclass(rw.FileModeWarning, DeprecationWarning)
    assert issubclass(rw.RequestsDependencyWarning, rw.RequestsWarning)
    assert requests.FileModeWarning is rw.FileModeWarning
    assert requests.RequestsDependencyWarning is rw.RequestsDependencyWarning


def test_file_mode_warning_still_emitted(tmp_path):
    import requests.utils as u
    import requests.warnings as rw

    p = tmp_path / "t.txt"
    p.write_text("abcd")
    length = getattr(u, "super_len")
    with open(p) as f, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert length(f) == 4
    assert any(issubclass(w.category, rw.FileModeWarning) for w in caught)
