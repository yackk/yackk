import io
import wave
from datetime import date
from pathlib import Path

import httpx
import pytest

from weather_studio import ffmpeg_util
from weather_studio.pipeline import run_poc01

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "windy_mock.html"


def _offline_weather_get(*args, **kwargs):
    raise httpx.ConnectError("blocked in test", request=httpx.Request("GET", "https://api.open-meteo.com/v1/forecast"))


class _FakeTypecastResponse:
    def __init__(self):
        self.status_code = 200
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            wf.writeframes(b"\x00\x00" * 22050 * 3)  # 3s of silence
        self._audio = buf.getvalue()
        self.text = ""

    def json(self):
        import base64

        return {
            "audio": base64.b64encode(self._audio).decode("ascii"),
            "words": [{"text": "테스트", "start": 0.0, "end": 3.0}],
        }


def _fake_narration_http_post(*args, **kwargs):
    return _FakeTypecastResponse()


@pytest.mark.skipif(not ffmpeg_util.is_available(), reason="ffmpeg not available in this environment")
def test_run_poc01_produces_spec_section_4_directory_structure(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("TYPECAST_API_KEY", "fake-key-for-test")

    result = run_poc01(
        city="Tokyo",
        output_root=tmp_path / "output",
        run_date=date(2026, 8, 22),
        windy_duration_sec=2,
        windy_target_url=f"file://{FIXTURE_PATH}",
        weather_http_get=_offline_weather_get,
        narration_http_post=_fake_narration_http_post,
    )

    out_dir = tmp_path / "output" / "Tokyo" / "2026-08-22"
    assert result.output_dir == out_dir

    assert (out_dir / "weather.json").exists()
    assert (out_dir / "script.txt").exists()
    assert (out_dir / "shotlist.json").exists()

    assert (out_dir / "windy").is_dir()
    assert (out_dir / "windy" / "shot01.mp4").exists()
    assert (out_dir / "windy" / "capture_status.json").exists()

    assert (out_dir / "stock").is_dir()
    assert (out_dir / "ai").is_dir()
    # no Veo credentials in this test -> AI scenes fall back to manual manifest
    assert (out_dir / "ai" / "manual_intervention_manifest.json").exists()

    assert (out_dir / "narration.wav").exists()
    assert result.narration_status["status"] == "generated"
    assert (out_dir / "captions.srt").exists()
    assert (out_dir / "final" / "output.mp4").exists()
    assert result.final_status["status"] == "assembled"

    # sanity on content, not just presence
    script_text = (out_dir / "script.txt").read_text(encoding="utf-8")
    assert "도쿄" in script_text
    assert result.weather["data_source"] == "offline_fallback"
