"""Contrôle qualité d'une vidéo longue AVANT mise en ligne.

Vérifie automatiquement (FFmpeg, aucun service payant) :
- format : 1920x1080, 30 i/s, H.264 + AAC, durée attendue ;
- image : pas d'écran noir > 1 s, pas d'image figée > 8 s ;
- son : présent, volume intégré entre -17 et -11 LUFS (cible -14) ;
- métadonnées : titre <= 100 car., chapitres valides pour YouTube (0:00, >= 3, >= 10 s chacun), tags <= 500 car. ;
- miniature : 1280x720, < 2 Mo.
Produit aussi une planche de 16 images (qc_sheet.jpg) pour un contrôle visuel humain/Claude.
Une erreur bloque la publication ; un avertissement est seulement signalé.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from PIL import Image


def _probe(video: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _ffmpeg_log(args: list[str]) -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args, "-f", "null", "-"],
                          capture_output=True, text=True).stderr


def _chapters(desc: str) -> list[int]:
    out = []
    for m in re.finditer(r"^(?:(\d+):)?(\d+):(\d{2}) ", desc, re.M):
        h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
        out.append(h * 3600 + mi * 60 + s)
    return out


def loudness(video: Path) -> float | None:
    """Volume intégré (LUFS) de la piste audio."""
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", _ffmpeg_log(["-i", str(video), "-vn", "-af", "ebur128"]))
    return float(m[-1]) if m else None


def contact_sheet(video: Path, duration: float, out: Path, n: int = 16) -> Path:
    tiles = []
    for k in range(n):
        t = duration * (k + 0.5) / n
        f = out.with_suffix(f".{k}.jpg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale='min(480,iw)':-2", str(f)], check=True)
        tiles.append(Image.open(f).convert("RGB"))
        f.unlink()
    w, h = tiles[0].size
    cols = 4 if w > h else 8
    sheet = Image.new("RGB", (w * cols, h * ((n + cols - 1) // cols)), (0, 0, 0))
    for k, im in enumerate(tiles):
        sheet.paste(im, ((k % cols) * w, (k // cols) * h))
    sheet.save(out, quality=85)
    return out


def check(video: Path, meta: dict | None = None, thumb: Path | None = None, expected_s: float | None = None,
          min_minutes: float = 8.0, sheet: bool = True, size: tuple[int, int] = (1920, 1080),
          min_seconds_hard: float = 0) -> dict:
    video = Path(video)
    errors, warnings, info = [], [], {}
    pr = _probe(video)
    v = next((s for s in pr["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in pr["streams"] if s["codec_type"] == "audio"), None)
    dur = float(pr["format"]["duration"])
    info["duration_s"] = round(dur, 1)
    if not v:
        errors.append("pas de piste vidéo")
    else:
        info["size"] = f"{v['width']}x{v['height']}"
        num, den = (int(x) for x in v["r_frame_rate"].split("/"))
        info["fps"] = round(num / den, 2)
        if (v["width"], v["height"]) != tuple(size):
            errors.append(f"résolution {info['size']} (attendu {size[0]}x{size[1]})")
        if abs(info["fps"] - 30) > 0.5:
            errors.append(f"{info['fps']} i/s (attendu 30)")
        if v.get("codec_name") != "h264" or v.get("pix_fmt") != "yuv420p":
            errors.append(f"codec {v.get('codec_name')}/{v.get('pix_fmt')} (attendu h264/yuv420p)")
    if not a:
        errors.append("pas de piste audio")
    if expected_s and abs(dur - expected_s) > max(2.0, expected_s * 0.01):
        errors.append(f"durée {dur:.1f} s au lieu de {expected_s:.1f} s (concat cassé ?)")
    if dur < min_seconds_hard:
        errors.append(f"durée {dur:.0f} s < {min_seconds_hard:.0f} s (minimum exigé par la plateforme)")
    if dur < min_minutes * 60:
        warnings.append(f"durée {dur / 60:.1f} min < {min_minutes} min (pas de mid-roll)")

    log = _ffmpeg_log(["-i", str(video), "-an", "-vf",
                       "blackdetect=d=1:pix_th=0.10,freezedetect=n=0.0005:d=8"])
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)
    freezes = re.findall(r"freeze_start: ([\d.]+)", log)
    if blacks:
        errors.append(f"{len(blacks)} écran(s) noir(s) > 1 s (1er à {float(blacks[0][0]):.0f} s)")
    if freezes:
        errors.append(f"{len(freezes)} image(s) figée(s) > 8 s (1re à {float(freezes[0]):.0f} s)")

    if a:
        lufs = loudness(video)
        if lufs is not None:
            info["lufs"] = lufs
            if not -17 <= lufs <= -11:
                errors.append(f"volume {lufs} LUFS (attendu -17..-11, cible -14)")

    if meta:
        title, desc = meta.get("title", ""), meta.get("description", "")
        if not 10 <= len(title) <= 100:
            errors.append(f"titre de {len(title)} caractères (10-100)")
        if len(desc) > 5000:
            errors.append("description > 5000 caractères")
        ch = _chapters(desc)
        info["chapters"] = len(ch)
        if ch:
            if ch[0] != 0 or len(ch) < 3:
                errors.append("chapitres invalides (le 1er doit être 0:00, au moins 3)")
            ends = ch[1:] + [int(dur)]
            if any(b - a_ < 10 for a_, b in zip(ch, ends)):
                errors.append("un chapitre dure moins de 10 s (YouTube ignore alors tous les chapitres)")
            if ch != sorted(ch) or ch[-1] >= dur:
                errors.append("chapitres hors durée ou dans le désordre")
        if len(",".join(meta.get("tags", []))) > 500:
            errors.append("tags > 500 caractères")
    if thumb is not None:
        thumb = Path(thumb)
        if not thumb.exists():
            errors.append("miniature absente")
        else:
            im = Image.open(thumb)
            if im.size != (1280, 720):
                errors.append(f"miniature {im.size} (attendu 1280x720)")
            if thumb.stat().st_size > 2 * 1024 * 1024:
                errors.append("miniature > 2 Mo")
    if sheet:
        info["sheet"] = str(contact_sheet(video, dur, video.parent / "qc_sheet.jpg"))
    rep = {"ok": not errors, "errors": errors, "warnings": warnings, "info": info}
    (video.parent / "qc.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2))
    return rep
