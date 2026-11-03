"""Held-out behavioral tests: add-log-parameter-get-debug-flag."""
import inspect

import pytest

from cs238_common import assert_all_pass_log_true, assert_fresh_imports, spy


def test_package_imports_fresh():
    assert_fresh_imports("flask", "flask.helpers", "flask.cli", "flask.app")


@pytest.mark.parametrize("log", [False, True])
@pytest.mark.parametrize("value, expected", [("", False), ("0", False), ("False", False), ("no", False),
                                             ("1", True), ("true", True), ("yes", True)])
def test_result_unchanged_by_log(value, expected, log, monkeypatch):
    from flask.helpers import get_debug_flag

    monkeypatch.setenv("FLASK_DEBUG", value)
    assert get_debug_flag(log=log) is expected
    monkeypatch.delenv("FLASK_DEBUG")
    assert get_debug_flag(log=log) is False


def test_log_defaults_to_false_and_logging_imported():
    import flask.helpers as h

    assert inspect.signature(h.get_debug_flag).parameters["log"].default is False
    assert getattr(h, "logging", None) is __import__("logging")


def test_non_test_callers_pass_log_true(monkeypatch):
    import werkzeug.serving
    from click.testing import CliRunner

    import flask
    import flask.app
    import flask.cli
    import flask.sansio.app

    sansio_calls = spy(monkeypatch, flask.sansio.app, "get_debug_flag")
    flask.Flask("cs238")                                           # App.make_config
    assert_all_pass_log_true(sansio_calls, "sansio App.make_config")

    # Never start a real server: Flask.run imports run_simple from werkzeug.serving at call
    # time, and cli.py binds `from werkzeug import run_simple` at import time.
    monkeypatch.setattr(werkzeug.serving, "run_simple", lambda *a, **kw: None)
    monkeypatch.setattr(flask.cli, "run_simple", lambda *a, **kw: None)
    monkeypatch.setenv("FLASK_DEBUG", "1")
    app_calls = spy(monkeypatch, flask.app, "get_debug_flag")
    flask.Flask("cs238").run()                                     # Flask.run with FLASK_DEBUG set
    assert_all_pass_log_true(app_calls, "Flask.run")

    cli_calls = spy(monkeypatch, flask.cli, "get_debug_flag")
    flask.cli.ScriptInfo(create_app=lambda: flask.Flask("cs238")).load_app()   # ScriptInfo.load_app
    result = CliRunner().invoke(flask.cli.run_command, obj=flask.cli.ScriptInfo(create_app=lambda: flask.Flask("cs238")))
    assert result.exit_code == 0, result.output                    # run_command
    assert_all_pass_log_true(cli_calls, "ScriptInfo.load_app / run_command")
    assert len(cli_calls) >= 2
