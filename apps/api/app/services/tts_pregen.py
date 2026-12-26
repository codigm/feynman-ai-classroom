"""Persona speech profile and bounded LRU pre-synthesis cache for instant hand playback."""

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
