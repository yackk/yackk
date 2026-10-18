from weather_studio import subtitles


def test_splits_on_sentence_punctuation():
    text = "이번 주말 도쿄 여행, 날씨 괜찮을까요? 기온은 20도예요. 우산을 챙기세요."
    cues = subtitles.generate_captions(text, narration_duration_sec=10.0)

    assert len(cues) == 3
    assert cues[0]["text"] == "이번 주말 도쿄 여행, 날씨 괜찮을까요?"
    assert cues[-1]["end"] == 10.0


def test_cue_timing_sums_to_total_duration():
    text = "짧은 문장. 조금 더 긴 두 번째 문장입니다."
    cues = subtitles.generate_captions(text, narration_duration_sec=8.0)

    assert cues[0]["start"] == 0.0
    assert cues[-1]["end"] == 8.0
    for a, b in zip(cues, cues[1:]):
        assert a["end"] == b["start"]


def test_single_sentence_with_no_punctuation():
    cues = subtitles.generate_captions("문장부호가 없는 원고", narration_duration_sec=5.0)

    assert len(cues) == 1
    assert cues[0]["start"] == 0.0
    assert cues[0]["end"] == 5.0


def test_write_captions_srt_produces_valid_srt_format(tmp_path):
    out_path = tmp_path / "captions.srt"
    cues = subtitles.write_captions_srt("첫 문장. 둘째 문장.", 6.0, out_path)

    content = out_path.read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> " in content
    assert "-->" in content
    assert len(cues) == 2


_WORD_TIMESTAMPS = [
    {"text": "이번", "start": 0.21, "end": 0.39},
    {"text": "주말", "start": 0.44, "end": 0.71},
    {"text": "도쿄", "start": 0.81, "end": 1.07},
    {"text": "여행,", "start": 1.12, "end": 1.37},
    {"text": "날씨", "start": 1.51, "end": 1.74},
    {"text": "괜찮을까요?", "start": 1.79, "end": 2.43},
    {"text": "우산을", "start": 2.72, "end": 3.02},
    {"text": "챙기세요.", "start": 3.07, "end": 3.70},
]


def test_cues_from_word_timestamps_breaks_on_sentence_punctuation():
    cues = subtitles.cues_from_word_timestamps(_WORD_TIMESTAMPS)

    assert len(cues) == 2
    assert cues[0]["text"] == "이번 주말 도쿄 여행, 날씨 괜찮을까요?"
    assert cues[0]["start"] == 0.21
    assert cues[0]["end"] == 2.43
    assert cues[1]["text"] == "우산을 챙기세요."
    assert cues[1]["start"] == 2.72
    assert cues[1]["end"] == 3.70


def test_cues_from_word_timestamps_breaks_on_max_chars():
    cues = subtitles.cues_from_word_timestamps(_WORD_TIMESTAMPS, max_chars=10)

    assert all(len(c["text"]) <= 14 for c in cues)  # some slack: breaks after exceeding, not before
    assert cues[0]["start"] == 0.21
    assert cues[-1]["end"] == 3.70


def test_write_captions_srt_from_words(tmp_path):
    out_path = tmp_path / "captions.srt"
    cues = subtitles.write_captions_srt_from_words(_WORD_TIMESTAMPS, out_path)

    content = out_path.read_text(encoding="utf-8")
    assert "이번 주말 도쿄 여행, 날씨 괜찮을까요?" in content
    assert len(cues) == 2


def test_generate_captions_empty_or_whitespace_script_does_not_crash():
    # degrades gracefully to one empty cue spanning the full narration
    # duration, rather than raising - found while auditing edge cases
    # 2026-10-02, no real-world caller produces this today (script.py always
    # returns non-empty text) but it's cheap to pin down.
    for script_text in ("", "   "):
        cues = subtitles.generate_captions(script_text, narration_duration_sec=10.0)
        assert cues == [{"start": 0.0, "end": 10.0, "text": ""}]
