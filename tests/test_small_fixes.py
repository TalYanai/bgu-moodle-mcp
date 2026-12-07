import time

import pytest

import bgu_manager as bm
import media


def test_video_url_needs_the_real_domain():
    assert bm._is_video_url("https://youtube.com/watch?v=1")
    assert bm._is_video_url("https://www.youtube.com/watch?v=1")
    assert not bm._is_video_url("https://youtube.com.evil.example/x")
    assert not bm._is_video_url("https://zoom.us/j/123")  # meeting link, not a recording
    assert bm._is_video_url("https://bgu.zoom.us/rec/share/abc")


def test_same_named_files_get_distinct_local_names():
    files = [{"filename": "תרגיל.pdf", "name": "תרגיל 1", "section": "שבוע 1"},
             {"filename": "תרגיל.pdf", "name": "תרגיל 2", "section": "שבוע 2"},
             {"filename": "סילבוס.pdf", "name": "סילבוס.pdf", "section": "כללי"}]
    bm._assign_local_names(files)
    names = [f["local_name"] for f in files]
    assert len(set(names)) == 3 and names[2] == "סילבוס.pdf"


def test_ids_are_unique_even_in_the_same_millisecond(api):
    for _ in range(5):
        api.add_makeup({"course": "x", "title": "t"})
    ids = [m["id"] for m in api.get_local()["makeups"]]
    assert len(set(ids)) == 5


def test_old_session_cookie_is_deleted(monkeypatch):
    store = {"moodle_session": "abc", "moodle_session_saved": str(int(time.time() - 15 * 86400))}
    monkeypatch.setattr(media.keyring, "get_password", lambda svc, k: store.get(k))
    monkeypatch.setattr(media.keyring, "delete_password", lambda svc, k: store.pop(k, None))
    with pytest.raises(media.MediaError):
        media._cookie()
    assert "moodle_session" not in store


def test_fresh_session_cookie_is_used(monkeypatch):
    store = {"moodle_session": "abc", "moodle_session_saved": str(int(time.time()))}
    monkeypatch.setattr(media.keyring, "get_password", lambda svc, k: store.get(k))
    assert media._cookie() == "abc"
