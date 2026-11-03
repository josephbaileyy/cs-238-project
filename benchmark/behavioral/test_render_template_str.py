"""Held-out behavioral tests: render-template-str."""
from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("flask", "flask.templating")


def test_renamed_everywhere():
    import flask
    import flask.templating as tpl

    assert flask.render_template_str is tpl.render_template_str
    assert not hasattr(flask, "render_template_string") and not hasattr(tpl, "render_template_string")


def test_rendering_still_works():
    import flask

    app = flask.Flask("cs238")
    with app.app_context():
        assert flask.render_template_str("{{ a }}+{{ b }}", a=1, b=2) == "1+2"
        assert flask.render_template_str("{{ x }}", x="<t>") == "&lt;t&gt;"
