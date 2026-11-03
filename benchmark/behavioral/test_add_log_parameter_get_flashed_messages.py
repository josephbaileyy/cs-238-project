"""Held-out behavioral tests: add-log-parameter-get-flashed-messages."""
import inspect

import pytest

from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("flask", "flask.helpers")


def test_log_defaults_to_false():
    import flask

    assert inspect.signature(flask.get_flashed_messages).parameters["log"].default is False


@pytest.mark.parametrize("log", [False, True])
def test_result_unchanged_by_log(log):
    import flask

    app = flask.Flask("cs238")
    app.secret_key = "k"
    with app.test_request_context():
        flask.flash("one")
        flask.flash("two", "error")
        flask.flash("three", "warning")
        assert flask.get_flashed_messages(log=log) == ["one", "two", "three"]
        assert flask.get_flashed_messages(with_categories=True, log=log) == [
            ("message", "one"), ("error", "two"), ("warning", "three")]
        assert flask.get_flashed_messages(category_filter=["error"], log=log) == ["two"]
        assert flask.get_flashed_messages(True, ["warning"], log=log) == [("warning", "three")]
