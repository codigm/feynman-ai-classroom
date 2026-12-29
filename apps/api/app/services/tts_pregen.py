"""Persona speech profile and bounded LRU pre-synthesis cache for instant hand playback."""

import asyncio
import shutil
from collections import OrderedDict
from dataclasses import dataclass

from app.core.primitives import sha256_canonical


@dataclass(frozen=True, slots=True)
class VoiceProfile:
    """Browser/cloud TTS synthesis parameters distinct per AI student persona."""

    persona_id: str
    pitch: float
    rate: float
    voice_hint: str


PERSONA_VOICES: dict[str, VoiceProfile] = {
    "priya": VoiceProfile("priya", pitch=1.08, rate=1.02, voice_hint="en-IN"),
    "marcus": VoiceProfile("marcus", pitch=0.94, rate=1.04, voice_hint="en-US"),
    "jamie": VoiceProfile("jamie", pitch=1.12, rate=0.96, voice_hint="en-GB"),
    "ash": VoiceProfile("ash", pitch=0.90, rate=1.06, voice_hint="en-US"),
    "sam": VoiceProfile("sam", pitch=0.98, rate=0.94, voice_hint="en-AU"),
}


class TTSAudioCache:
    """Bounded LRU cache for pre-synthesized audio bytes or speech cues."""

    def __init__(self, max_items: int = 64) -> None:
        self._max_items = max(1, max_items)
        self._cache: OrderedDict[str, bytes] = OrderedDict()

    @staticmethod
    def key_for(persona_id: str, text: str) -> str:
        return sha256_canonical({"persona_id": persona_id, "text": text.strip()})

    def put(self, persona_id: str, text: str, audio_bytes: bytes) -> str:
        key = self.key_for(persona_id, text)
        self._cache[key] = audio_bytes
        self._cache.move_to_end(key)
        while len(self._cache) > self._max_items:
            self._cache.popitem(last=False)
        return key

    def get(self, key: str) -> bytes | None:
        val = self._cache.get(key)
        if val is not None:
            self._cache.move_to_end(key)
        return val


def build_tts_cue(persona_id: str, text: str) -> dict[str, object]:
    """Build playback metadata sent on grant_floor so the client speaks immediately."""
    profile = PERSONA_VOICES.get(
        persona_id,
        VoiceProfile(persona_id, pitch=1.0, rate=1.0, voice_hint="en-US"),
    )
    return {
        "persona_id": persona_id,
        "text": text,
        "pitch": profile.pitch,
        "rate": profile.rate,
        "voice_hint": profile.voice_hint,
        "cache_key": TTSAudioCache.key_for(persona_id, text),
    }


_EDGE_NEURAL_VOICES: dict[str, str] = {
    "priya": "en-IN-NeerjaNeural",
    "marcus": "en-US-GuyNeural",
    "jamie": "en-GB-SoniaNeural",
    "ash": "en-US-AndrewNeural",
    "sam": "en-AU-WilliamNeural",
}

_ESPEAK_PERSONA_ARGS: dict[str, tuple[str, str, str]] = {
    "priya": ("en-us+f3", "168", "58"),
    "marcus": ("en-us+m2", "162", "42"),
    "jamie": ("en-gb+f2", "158", "62"),
    "ash": ("en-us+m3", "170", "38"),
    "sam": ("en-gb", "152", "48"),
}

_TTS_AUDIO_CACHE = TTSAudioCache(max_items=64)
_TTS_MIME_CACHE: dict[str, str] = {}


async def _synthesize_edge_tts_mp3(persona_id: str, text: str) -> bytes | None:
    try:
        import edge_tts

        voice = _EDGE_NEURAL_VOICES.get(persona_id, "en-US-AriaNeural")
        comm = edge_tts.Communicate(text, voice)
        chunks: list[bytes] = []

        async def _collect() -> None:
            async for msg in comm.stream():
                if msg.get("type") == "audio":
                    data = msg.get("data")
                    if isinstance(data, (bytes, bytearray)):
                        chunks.append(bytes(data))

        await asyncio.wait_for(_collect(), timeout=6.0)
        mp3 = b"".join(chunks)
        return mp3 if mp3 else None
    except Exception:
        return None


async def synthesize_tts_audio(persona_id: str, text: str) -> tuple[bytes, str] | None:
    """Synthesize clear neural MP3 speech via edge-tts, falling back to local espeak-ng WAV."""
    cleaned = " ".join(text.strip().split())[:600]
    if not cleaned:
        return None

    cache_key = TTSAudioCache.key_for(persona_id, cleaned)
    cached = _TTS_AUDIO_CACHE.get(cache_key)
    if cached is not None:
        return cached, _TTS_MIME_CACHE.get(cache_key, "audio/mpeg")

    # Prefer natural neural voices via edge-tts when online
    mp3_bytes = await _synthesize_edge_tts_mp3(persona_id, cleaned)
    if mp3_bytes:
        _TTS_AUDIO_CACHE.put(persona_id, cleaned, mp3_bytes)
        _TTS_MIME_CACHE[cache_key] = "audio/mpeg"
        return mp3_bytes, "audio/mpeg"

    # Offline fallback: local espeak-ng WAV
    wav_bytes = await synthesize_tts_wav(persona_id, cleaned)
    if wav_bytes:
        return wav_bytes, "audio/wav"
    return None


async def synthesize_tts_wav(persona_id: str, text: str) -> bytes | None:
    """Synthesize persona speech to WAV bytes via local espeak-ng, cached in LRU memory."""
    cleaned = " ".join(text.strip().split())[:600]
    if not cleaned:
        return None

    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak_bin:
        return None

    voice, speed, pitch = _ESPEAK_PERSONA_ARGS.get(persona_id, ("en-us", "160", "50"))
    proc = await asyncio.create_subprocess_exec(
        espeak_bin,
        "-v",
        voice,
        "-s",
        speed,
        "-p",
        pitch,
        "--stdout",
        "--",
        cleaned,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    stdout, _ = await proc.communicate()
    if proc.returncode != 0 or not stdout:
        return None
    cache_key = TTSAudioCache.key_for(persona_id, cleaned)
    _TTS_AUDIO_CACHE.put(persona_id, cleaned, stdout)
    _TTS_MIME_CACHE[cache_key] = "audio/wav"
    return stdout
