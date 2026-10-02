"""Generates captions.srt from script text (spec section 12 "자막 생성").

Two ways to get cue timing:

  - `cues_from_word_timestamps()` - preferred. Typecast's timestamped TTS
    endpoint (narration.py) returns real per-word `{text, start, end}` timing
    alongside the audio; this groups words into readable caption lines
    without needing any separate alignment step.
  - `generate_captions()` - estimate fallback, used only when real
    timestamps aren't available (the macOS `say` dev fallback, or
    hand-recorded narration via the manual-intervention path have no word
    timing). Splits on Korean sentence-ending punctuation and allocates each
    chunk's on-screen time proportional to its share of the script's total
    character count, scaled to the actual narration audio duration.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _split_sentences(text: str) -> list[str]:
    chunks = [c.strip() for c in _SENTENCE_SPLIT_RE.split(text.strip()) if c.strip()]
    return chunks or [text.strip()]


def _format_timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    millis = round((secs - int(secs)) * 1000)
    return f"{int(hours):02d}:{int(minutes):02d}:{int(secs):02d},{millis:03d}"


def generate_captions(script_text: str, narration_duration_sec: float) -> list[dict[str, Any]]:
    """Return caption cues: [{"start": float, "end": float, "text": str}, ...]."""
    sentences = _split_sentences(script_text)
    total_chars = sum(len(s) for s in sentences) or 1

    cues = []
    cursor = 0.0
    for sentence in sentences:
        share = len(sentence) / total_chars
        duration = narration_duration_sec * share
        cues.append({"start": cursor, "end": cursor + duration, "text": sentence})
        cursor += duration

    if cues:
        cues[-1]["end"] = narration_duration_sec
    return cues


def cues_to_srt(cues: list[dict[str, Any]]) -> str:
    lines = []
    for i, cue in enumerate(cues, start=1):
        lines.append(str(i))
        lines.append(f"{_format_timestamp(cue['start'])} --> {_format_timestamp(cue['end'])}")
        lines.append(cue["text"])
        lines.append("")
    return "\n".join(lines)


def write_captions_srt(script_text: str, narration_duration_sec: float, out_path: Path) -> list[dict[str, Any]]:
    cues = generate_captions(script_text, narration_duration_sec)
    Path(out_path).write_text(cues_to_srt(cues), encoding="utf-8")
    return cues


_MAX_CUE_CHARS = 24  # keep on-screen lines short enough to read comfortably


def cues_from_word_timestamps(
    words: list[dict[str, Any]], max_chars: int = _MAX_CUE_CHARS
) -> list[dict[str, Any]]:
    """Group Typecast's word-level timestamps into caption cues.

    Breaks a cue at sentence-ending punctuation (attached to the word text,
    e.g. "챙기세요.") or once it would exceed `max_chars`, whichever comes
    first - same readability goal as generate_captions(), but timed from the
    real per-word start/end instead of an estimate.
    """
    cues: list[dict[str, Any]] = []
    bucket: list[dict[str, Any]] = []
    text = ""

    def _flush() -> None:
        nonlocal bucket, text
        if bucket:
            cues.append({"start": bucket[0]["start"], "end": bucket[-1]["end"], "text": text})
        bucket, text = [], ""

    for word in words:
        candidate = f"{text} {word['text']}".strip() if text else word["text"]
        if bucket and len(candidate) > max_chars:
            _flush()
            candidate = word["text"]
        bucket.append(word)
        text = candidate
        if word["text"].rstrip().endswith((".", "!", "?")):
            _flush()
    _flush()

    return cues


def write_captions_srt_from_words(words: list[dict[str, Any]], out_path: Path) -> list[dict[str, Any]]:
    cues = cues_from_word_timestamps(words)
    Path(out_path).write_text(cues_to_srt(cues), encoding="utf-8")
    return cues
