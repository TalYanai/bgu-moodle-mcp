"""Recordings scraper: never replaces good data with nothing when the page changes."""
import json

import pytest

import bgu_manager as bm
import media

ROW = ('<tr class="" id="videoslist_table_r{i}">'
       '<td class="cell c0"><a href="viewvideo.php?id={vid}&courseid=5&type=2">▶</a></td>'
       '<td class="cell c1">שיעור {i}</td><td class="cell c2">01</td><td class="cell c3">1:20:00</td>'
       '<td class="cell c4">ד"ר כהן</td><td class="cell c5 lastcol">0{d}-11-2026 10:00</td></tr>')


def page(n_total, ids):
    rows = "".join(ROW.format(i=i, vid=v, d=(i % 9) + 1) for i, v in enumerate(ids))
    return f"<div>{n_total} סרטונים</div><table>{rows}</table>"


def test_parses_cells_with_extra_classes():
    p = media.parse_page(page(1, ["a1"]), 5)
    assert p["total"] == 1 and p["rows"][0]["created_at"].startswith("2026-11-0")
    assert p["rows"][0]["owner"] and p["rows"][0]["duration"] == "1:20:00"


def test_changed_page_raises_instead_of_returning_empty(monkeypatch):
    monkeypatch.setattr(media, "_get", lambda url: "<html>new layout</html>")
    with pytest.raises(media.MediaError):
        media.fetch_course(5)


def test_total_but_no_rows_raises(monkeypatch):
    monkeypatch.setattr(media, "_get", lambda url: "<div>12 סרטונים</div><table></table>")
    with pytest.raises(media.MediaError):
        media.fetch_course(5)


def test_same_query_on_every_page_and_stops_on_repeats(monkeypatch):
    urls = []

    def get(url):
        urls.append(url)
        return page(5, ["a", "b"])  # the server keeps returning the same two rows
    monkeypatch.setattr(media, "_get", get)
    r = media.fetch_course(5)
    assert all("sortcourse" in u for u in urls) and len(urls) == 2
    assert r["complete"] is False and len(r["rows"]) == 2


def test_refresh_media_keeps_previous_rows_on_error(api, monkeypatch):
    old = {"courses": {"5": {"rows": [{"course_id": 5, "entry_link": "x", "owner": "", "title_type": "lecture"}]}},
           "fetched": 1}
    bm._save(bm.MEDIA_FILE, old)
    monkeypatch.setattr(api, "_courses", lambda d=None: {5: "קורס"})
    monkeypatch.setattr(media, "_get", lambda url: "<html>new layout</html>")
    r = api.refresh_media()
    assert not r["ok"]
    stored = json.loads(bm.MEDIA_FILE.read_text(encoding="utf-8"))
    assert stored["courses"]["5"]["rows"] and stored["fetched"] == 1
