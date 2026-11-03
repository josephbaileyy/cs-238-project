"""Held-out behavioral tests: debughelpers-to-helpers.py."""
import pytest

from cs238_common import assert_fresh_imports

MOVED = ["attach_enctype_error_multidict", "_dump_loader_info", "explain_template_loading_attempts"]


def test_package_imports_fresh_in_any_order():
    assert_fresh_imports("flask", "flask.helpers", "flask.debughelpers", "flask.templating", "flask.wrappers")


def test_functions_moved_classes_stay():
    import flask.debughelpers as d
    import flask.helpers as h

    for name in MOVED:
        assert callable(getattr(h, name)), name
        assert not hasattr(d, name) or getattr(d, name) is getattr(h, name), f"{name} still defined in debughelpers"
    for cls in ["UnexpectedUnicodeError", "DebugFilesKeyError", "FormDataRoutingRedirect"]:
        assert isinstance(getattr(d, cls), type), cls


def test_enctype_error_still_raised_in_debug():
    import flask
    from flask.debughelpers import DebugFilesKeyError

    app = flask.Flask("cs238")
    app.debug = True
    app.testing = True

    @app.route("/", methods=["POST"])
    def index():
        return flask.request.files["foo"].filename

    with pytest.raises(DebugFilesKeyError):
        app.test_client().post("/", data={"foo": "not a file"})


def test_template_loading_explanation_still_logged(monkeypatch):
    import flask
    import jinja2

    app = flask.Flask("cs238")
    app.config["EXPLAIN_TEMPLATE_LOADING"] = True
    logged = []
    monkeypatch.setattr(app.logger, "info", lambda msg, *a, **kw: logged.append(msg))
    with app.app_context(), pytest.raises(jinja2.TemplateNotFound):
        flask.render_template("missing.html")
    assert logged and "Locating template 'missing.html'" in logged[0]
    assert "Error: the template could not be found." in logged[0]
