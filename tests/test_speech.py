"""Testy diktování bez skutečného modelu – musí projít i tam, kde faster-whisper není nainstalovaný."""
from __future__ import annotations

import sys
import types

import pytest
from fastapi.testclient import TestClient

from story2data import speech
from story2data.api import main

client = TestClient(main.app)


@pytest.fixture
def ready(tmp_path, monkeypatch):
    """Tváří se, že knihovna i model jsou k dispozici; model i dekodér jsou napodobené."""
    monkeypatch.setenv("S2D_STT_MODEL_DIR", str(tmp_path))
    monkeypatch.setenv("S2D_STT_MODEL", "small")
    (tmp_path / "faster-whisper-small").mkdir()
    (tmp_path / "faster-whisper-small" / "model.bin").write_bytes(b"x")
    monkeypatch.setattr(speech.importlib.util, "find_spec", lambda name: object())
    calls = {}

    class Model:
        def transcribe(self, samples, **options):
            calls.update(options, samples=len(samples))
            return [types.SimpleNamespace(text=" Dvanáct prodejen "), types.SimpleNamespace(text="ve čtyřech regionech. ")], None

    def decode_audio(stream, sampling_rate):
        data = stream.read()
        if data == b"rozbite":
            raise ValueError("invalid data")
        return [0.0] * (sampling_rate * (400 if data == b"dlouhe" else 2))

    audio = types.ModuleType("faster_whisper.audio")
    audio.decode_audio = decode_audio
    monkeypatch.setitem(sys.modules, "faster_whisper", types.ModuleType("faster_whisper"))
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", audio)
    monkeypatch.setattr(speech, "_model", Model())
    monkeypatch.setattr(speech, "_loaded", ("cpu", "int8"))
    return calls


def test_status_explains_how_to_enable(tmp_path, monkeypatch):
    monkeypatch.setenv("S2D_STT_MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(speech.importlib.util, "find_spec", lambda name: None)
    status = client.get("/api/speech").json()
    assert status["available"] is False and "setup_speech.py" in status["reason"]
    monkeypatch.setattr(speech.importlib.util, "find_spec", lambda name: object())
    assert "není stažený" in client.get("/api/speech").json()["reason"]
    response = client.post("/api/transcribe", content=b"audio")
    assert response.status_code == 503 and "setup_speech.py" in response.json()["detail"]


def test_transcribe_joins_segments_in_czech_with_silence_filter(ready):
    response = client.post("/api/transcribe", content=b"audio", headers={"Content-Type": "audio/mp4"})
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "Dvanáct prodejen ve čtyřech regionech." and body["seconds"] == 2.0 and body["device"] == "cpu"
    assert ready["language"] == "cs" and ready["vad_filter"] is True and ready["condition_on_previous_text"] is False


@pytest.mark.parametrize("audio, message", [(b"", "prázdná"), (b"rozbite", "nejde přečíst"), (b"dlouhe", "delší")])
def test_bad_recordings_are_rejected(ready, audio, message):
    response = client.post("/api/transcribe", content=audio)
    assert response.status_code == 422 and message in response.json()["detail"]


def test_too_large_upload(ready, monkeypatch):
    monkeypatch.setattr(speech, "MAX_AUDIO_BYTES", 10)
    assert client.post("/api/transcribe", content=b"x" * 11).status_code == 413


def test_cpu_is_the_fallback_when_gpu_fails(ready, monkeypatch):
    monkeypatch.setattr(speech, "_model", None)
    monkeypatch.setattr(speech, "_add_nvidia_libraries", lambda: None)
    monkeypatch.setattr(speech, "_candidates", lambda: [("cuda", "int8_float16"), ("cpu", "int8")])
    model = object()

    def create(device, compute_type):
        if device == "cuda":
            raise RuntimeError("Library cublas64_12.dll is not found")
        return model

    monkeypatch.setattr(speech, "_create", create)
    assert speech._load() is model and speech._loaded == ("cpu", "int8")


def test_nvidia_libraries_are_touched_only_on_windows(monkeypatch):
    # na Macu a Linuxu se nesmí volat nic, co existuje jen ve Windows (os.add_dll_directory)
    monkeypatch.setattr(speech.sys, "platform", "darwin")
    monkeypatch.delattr(speech.os, "add_dll_directory", raising=False)
    speech._add_nvidia_libraries()


def test_forced_cpu(monkeypatch):
    monkeypatch.setenv("S2D_STT_DEVICE", "cpu")
    assert speech._candidates() == [("cpu", "int8")]


@pytest.mark.parametrize("container, codec", [("wav", "pcm_s16le"), ("webm", "libopus"), ("mp4", "aac")])
def test_real_decoder_reads_browser_formats(container, codec):
    """Skutečné čtení zvuku (webm = Chrome/Edge/Firefox, mp4 = Safari). Hlídá i neslučitelné verze av a faster-whisper."""
    pytest.importorskip("faster_whisper")
    import io

    import av
    import numpy as np
    from faster_whisper.audio import decode_audio

    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format=container) as output:
        stream = output.add_stream(codec, rate=48000)
        stream.layout = "mono"
        tone = (np.sin(np.linspace(0, 2000 * np.pi, 48000)) * 8000).astype(np.int16)
        for start in range(0, 48000, 960):
            frame = av.AudioFrame.from_ndarray(tone[start:start + 960].reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = 48000
            output.mux(stream.encode(frame))
        output.mux(stream.encode(None))
    samples = decode_audio(io.BytesIO(buffer.getvalue()), sampling_rate=16000)
    assert 0.9 < len(samples) / 16000 < 1.2
