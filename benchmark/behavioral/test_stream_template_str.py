"""Held-out behavioral tests: stream-template-str."""
from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("flask", "flask.templating")


def test_core_renamed_public_name_kept():
    import flask
    import flask.templating as tpl

    assert hasattr(tpl, "stream_template_str") and not hasattr(tpl, "stream_template_string")
    assert flask.stream_template_string is tpl.stream_template_str
    assert not hasattr(flask, "stream_template_str")


def test_streaming_still_works():
    import flask

    app = flask.Flask("cs238")
    with app.test_request_context():
        assert "".join(flask.stream_template_string("{{ a }}-{{ b }}", a=1, b=2)) == "1-2"
