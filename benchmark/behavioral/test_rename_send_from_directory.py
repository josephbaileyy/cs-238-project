"""Held-out behavioral tests: rename-send-from-directory."""
from cs238_common import assert_fresh_imports


def test_package_imports_fresh():
    assert_fresh_imports("flask", "flask.helpers", "flask.app", "flask.blueprints")


def test_renamed_but_public_name_kept():
    import flask
    import flask.helpers as h

    assert hasattr(h, "send_from_directory_helper") and not hasattr(h, "send_from_directory")
    assert flask.send_from_directory is h.send_from_directory_helper


def test_serving_still_works(tmp_path):
    import flask

    (tmp_path / "hello.txt").write_text("hi")
    app = flask.Flask("cs238", static_folder=str(tmp_path), static_url_path="/static")
    bp = flask.Blueprint("bp", "cs238", static_folder=str(tmp_path), static_url_path="/bpstatic")
    app.register_blueprint(bp)
    with app.test_request_context():
        rv = flask.send_from_directory(str(tmp_path), "hello.txt")
        rv.direct_passthrough = False
        assert rv.get_data() == b"hi"
        rv.close()
    client = app.test_client()
    for url in ["/static/hello.txt", "/bpstatic/hello.txt"]:      # Flask and Blueprint static routes
        rv = client.get(url)
        assert rv.status_code == 200 and rv.data == b"hi", url
        rv.close()
