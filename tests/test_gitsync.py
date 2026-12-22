import csv
import io

from shortfarm.gitsync import merge_videos
from shortfarm.ledger import VIDEO_FIELDS


def _csv(rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=VIDEO_FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()


def test_merge_keeps_both_sides_and_updates():
    up = _csv([{"run_id": "a", "status": "published", "youtube_id": "A"},
               {"run_id": "b", "status": "published", "youtube_id": "B", "description": "l1\nl2"}])
    mine = _csv([{"run_id": "a", "status": "published", "youtube_id": "A"},
                 {"run_id": "c", "status": "rendered"}])
    mine = mine.replace("c,,rendered", "c,,rendered")
    rows = list(csv.DictReader(io.StringIO(merge_videos(up, mine))))
    assert [r["run_id"] for r in rows] == ["a", "b", "c"]
    assert rows[1]["description"] == "l1\nl2"
    mine2 = _csv([{"run_id": "c", "status": "published", "youtube_id": "C"}])
    rows = list(csv.DictReader(io.StringIO(merge_videos(merge_videos(up, mine), mine2))))
    assert rows[2]["youtube_id"] == "C" and rows[2]["status"] == "published"


def test_three_way_keeps_upstream_edit():
    base = _csv([{"run_id": "a", "status": "rendered", "title": "T"}])
    up = _csv([{"run_id": "a", "status": "rendered", "title": "T2"}])
    mine = _csv([{"run_id": "a", "status": "published", "title": "T"}])
    r = list(csv.DictReader(io.StringIO(merge_videos(up, mine, base))))[0]
    assert r["title"] == "T2" and r["status"] == "published"
