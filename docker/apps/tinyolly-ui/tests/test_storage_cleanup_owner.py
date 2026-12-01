from app import dependencies


def test_ui_leaves_cleanup_to_the_receiver(monkeypatch):
    seen = {}
    monkeypatch.setattr(dependencies, "Storage", lambda **kwargs: seen.update(kwargs))
    dependencies.get_storage.__wrapped__()      # bypass the cache: do not leave the fake behind
    assert seen == {"cleanup": False}
