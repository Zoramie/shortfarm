import subprocess

from shortfarm.qc import _chapters, check


def test_chapters_parse():
    assert _chapters("0:00 Round 1\n1:05 Round 2\n1:02:03 Round 3\nnot 4:00") == [0, 65, 3723]


def test_qc_rejects_bad_video(tmp_path):
    v = tmp_path / "bad.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30:d=3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)], check=True)
    meta = {"title": "x", "description": "0:00 A\n0:05 B", "tags": []}
    rep = check(v, meta, tmp_path / "missing.jpg", expected_s=60, min_minutes=8, sheet=False)
    errs = " ".join(rep["errors"])
    assert not rep["ok"]
    for needle in ("résolution", "audio", "durée", "noir", "titre", "chapitres", "miniature"):
        assert needle in errs, needle
