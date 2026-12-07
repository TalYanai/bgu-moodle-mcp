import json

import bgu_manager as bm


def test_locked_file_is_not_treated_as_corrupt(api, monkeypatch):
    bm.DATA_FILE.write_text(json.dumps({"exams": [{"id": "e1"}]}), encoding="utf-8")
    real = bm.Path.read_text

    def locked(self, *a, **k):
        if self == bm.DATA_FILE:
            raise PermissionError("locked by antivirus")
        return real(self, *a, **k)
    monkeypatch.setattr(bm.Path, "read_text", locked)
    monkeypatch.setattr(bm.time, "sleep", lambda x: None)
    d = api.get_local()
    assert d.get("_transient") and d["settings"]["submit_mode"] == "off"
    assert "_error" in api._mutate(lambda dd: dd.__setitem__("exams", []))  # nothing saved over the real file
    assert not list(bm.DATA_DIR.glob("data.corrupt-*"))
    assert not api._data_error
    monkeypatch.setattr(bm.Path, "read_text", real)
    assert api.get_local()["exams"] == [{"id": "e1"}]  # back to normal, no restart needed


def test_corrupt_file_blocks_saving_and_is_copied_aside(api):
    bm.DATA_FILE.write_text("{not json", encoding="utf-8")
    assert api.get_local().get("_error")
    assert list(bm.DATA_DIR.glob("data.corrupt-*"))
    assert "_error" in api._mutate(lambda d: None)
    assert bm.DATA_FILE.read_text(encoding="utf-8") == "{not json"


def test_rolling_backups_keep_seven(api, monkeypatch):
    monkeypatch.setattr(bm, "BACKUP_EVERY", 0)
    stamps = iter(f"20261202-1200{i:02d}" for i in range(20))

    class _Now:
        @staticmethod
        def now():
            class _T:
                def strftime(self, f):
                    return next(stamps)
            return _T()
    monkeypatch.setattr(bm, "datetime", _Now)
    for i in range(10):
        api._mutate(lambda d, i=i: d.__setitem__("exams", [{"id": str(i)}]))
    backups = sorted((bm.DATA_DIR / "backups").glob("data-*.json"))
    assert len(backups) == 7
    assert json.loads(backups[-1].read_text(encoding="utf-8"))["exams"] == [{"id": "8"}]


def test_backups_are_spaced_out(api):
    for i in range(5):
        api._mutate(lambda d, i=i: d.__setitem__("exams", [{"id": str(i)}]))
    assert len(list((bm.DATA_DIR / "backups").glob("data-*.json"))) == 1


def test_migration_picks_the_fullest_old_copy(tmp_path, monkeypatch):
    empty, full = tmp_path / "roaming", tmp_path / "pkg"
    for d, n in ((empty, 0), (full, 3)):
        d.mkdir()
        (d / "data.json").write_text(json.dumps({"exams": [{"id": str(i)} for i in range(n)]}), encoding="utf-8")
    (full / "media.json").write_text("{}", encoding="utf-8")
    new = tmp_path / "new"
    monkeypatch.setattr(bm, "DATA_DIR", new)
    monkeypatch.setattr(bm, "LEGACY_DIRS", [empty, full])
    assert bm.Api._migrate_legacy() == str(full)
    assert len(json.loads((new / "data.json").read_text(encoding="utf-8"))["exams"]) == 3
    assert (new / "media.json").exists()
    assert bm.Api._migrate_legacy() == ""  # never twice
