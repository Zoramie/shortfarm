"""Voix off courte (questions/réponses). Moteurs : edge (gratuit, neuronal), elevenlabs, espeak (hors-ligne), none."""
from __future__ import annotations

import asyncio
import hashlib
import subprocess
from pathlib import Path

import numpy as np

from .config import env

SR = 48000


def decode(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


async def _edge(text: str, voice: str, rate: str, out: Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text, voice, rate=rate).save(str(out))


def speak(text: str, cfg: dict, cache: Path) -> np.ndarray | None:
    t = cfg["tts"]
    engine = t["engine"]
    if engine == "none" or not text:
        return None
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{engine}|{t}|{text}".encode()).hexdigest()[:16]

    if engine == "edge":
        out = cache / f"{key}.mp3"
        if not out.exists():
            try:
                asyncio.run(_edge(text, t["edge_voice"], t.get("edge_rate", "+0%"), out))
            except Exception as e:  # service indisponible : on retombe sur espeak plutôt que d'échouer
                print(f"[tts] edge-tts indisponible ({e}), repli sur espeak")
                out.unlink(missing_ok=True)
                return speak(text, {**cfg, "tts": {**t, "engine": "espeak"}}, cache)
    elif engine == "elevenlabs":
        import requests

        out = cache / f"{key}.mp3"
        if not out.exists():
            r = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{t['elevenlabs_voice_id']}",
                headers={"xi-api-key": env("ELEVENLABS_API_KEY")},
                json={"text": text, "model_id": "eleven_multilingual_v2"}, timeout=120)
            r.raise_for_status()
            out.write_bytes(r.content)
    elif engine == "espeak":
        out = cache / f"{key}.wav"
        if not out.exists():
            lang = {"en": "en-us"}.get(cfg["channel"]["language"], cfg["channel"]["language"])
            subprocess.run(["espeak-ng", "-v", f"{lang}+m3", "-s", "170", "-w", str(out), text], check=True)
    else:
        raise ValueError(f"Moteur TTS inconnu : {engine}")
    return decode(out)
