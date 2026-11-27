"""Přepis diktování na text lokálním modelem Whisper (faster-whisper). Zvuk neopouští počítač a neukládá se.

Nepovinná součást: bez balíčku nebo staženého modelu je diktování jen vypnuté, zbytek aplikace běží dál.
Zapnutí:  python scripts/setup_speech.py

Běží na Windows, macOS i Linuxu. S kartou NVIDIA se počítá na ní, jinak na procesoru (na Macu vždy –
knihovna CTranslate2 grafiku Apple neumí).

Nastavení (proměnné prostředí nebo .env):
  S2D_STT_MODEL      velikost modelu, výchozí large-v3-turbo (slabší počítač: small)
  S2D_STT_DEVICE     auto (výchozí) | cpu | cuda
  S2D_STT_MODEL_DIR  kde modely leží, výchozí <repo>/models
"""
from __future__ import annotations

import importlib.util
import io
import os
import sys
import threading
import time
from pathlib import Path

from story2data.config import ROOT

DEFAULT_MODEL = "large-v3-turbo"
LANGUAGE = "cs"
MAX_AUDIO_BYTES = 15 * 1024 * 1024
MAX_AUDIO_SECONDS = 180
# slova z oboru pomáhají modelu se jmény a termíny
PROMPT = "Popis maloobchodní firmy: prodejny, regiony, dodavatelé, zpoždění dodávek, zásoby, cenová válka, reklamní kampaň, tržby."

_lock = threading.Lock()          # jeden model v paměti, přepisy jdou po sobě
_model = None
_loaded: tuple[str, str] | None = None      # (zařízení, přesnost)


class SpeechUnavailable(RuntimeError):
    """Diktování nejde použít; zpráva je určená uživateli."""


class BadAudio(ValueError):
    """Nahrávku nejde přepsat (poškozená, moc dlouhá, prázdná)."""


def _setting(name: str, default: str) -> str:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=False)
    except ImportError:
        pass
    return os.getenv(name, "").split("#")[0].strip() or default


def model_name() -> str:
    return _setting("S2D_STT_MODEL", DEFAULT_MODEL)


def model_path(name: str | None = None) -> Path:
    base = Path(_setting("S2D_STT_MODEL_DIR", str(ROOT / "models")))
    return base / f"faster-whisper-{name or model_name()}"


def status() -> dict:
    """Pro UI: jestli diktování jde použít, a když ne, jak ho zapnout."""
    reason = None
    if importlib.util.find_spec("faster_whisper") is None:
        reason = "Chybí knihovna pro přepis řeči. Zapnete ji příkazem: python scripts/setup_speech.py"
    elif not (model_path() / "model.bin").exists():
        reason = f"Model {model_name()} není stažený. Stáhnete ho příkazem: python scripts/setup_speech.py"
    return {"available": reason is None, "reason": reason, "model": model_name(), "device": _loaded[0] if _loaded else None}


def _add_nvidia_libraries() -> None:
    """Windows: knihovny CUDA z balíčků nvidia-* nejsou na PATH, přidají se ručně. Jinde se nic nedělá."""
    if sys.platform != "win32":
        return
    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations or []) if spec else []:
        for folder in Path(root).glob("*/bin"):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"


def _candidates() -> list[tuple[str, str]]:
    wanted = _setting("S2D_STT_DEVICE", "auto").lower()
    cpu = [("cpu", "int8")]
    if wanted == "cpu":
        return cpu
    import ctranslate2

    gpu = [("cuda", "int8_float16")] if ctranslate2.get_cuda_device_count() > 0 else []
    if wanted == "cuda":
        if not gpu:
            raise SpeechUnavailable("S2D_STT_DEVICE=cuda, ale karta NVIDIA s CUDA tu není.")
        return gpu
    return gpu + cpu


def _create(device: str, compute_type: str):
    import numpy as np
    from faster_whisper import WhisperModel

    model = WhisperModel(str(model_path()), device=device, compute_type=compute_type, local_files_only=True)
    # chybějící knihovny grafiky se projeví až při prvním výpočtu -> zkusit hned, ať jde přejít na procesor
    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language=LANGUAGE, beam_size=1)
    list(segments)
    return model


def _load():
    global _model, _loaded
    if _model is None:
        _add_nvidia_libraries()
        errors = []
        for device, compute_type in _candidates():
            try:
                _model, _loaded = _create(device, compute_type), (device, compute_type)
                break
            except Exception as exc:                    # knihovny CUDA hlásí chyby různými typy
                errors.append(f"{device}: {exc}")
        if _model is None:
            raise SpeechUnavailable("Model pro přepis se nepodařilo načíst. " + " | ".join(errors))
    return _model


def transcribe(audio: bytes) -> dict:
    """Nahrávka (webm, mp4, wav, ogg…) -> {text, seconds, took, device, model}."""
    state = status()
    if not state["available"]:
        raise SpeechUnavailable(state["reason"])
    if not audio:
        raise BadAudio("Nahrávka je prázdná.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise BadAudio("Nahrávka je moc velká.")
    from faster_whisper.audio import decode_audio

    try:
        samples = decode_audio(io.BytesIO(audio), sampling_rate=16000)
    except Exception as exc:                            # PyAV hlásí poškozený soubor různými typy
        raise BadAudio("Nahrávku nejde přečíst.") from exc
    seconds = len(samples) / 16000
    if seconds > MAX_AUDIO_SECONDS:
        raise BadAudio(f"Nahrávka je delší než {MAX_AUDIO_SECONDS // 60} minuty.")
    began = time.monotonic()
    with _lock:
        model = _load()
        # vad_filter vyřadí ticho, na kterém si Whisper jinak vymýšlí text
        segments, _ = model.transcribe(samples, language=LANGUAGE, beam_size=5, vad_filter=True,
                                       initial_prompt=PROMPT, condition_on_previous_text=False)
        text = " ".join(segment.text.strip() for segment in segments).strip()
    return {"text": text, "seconds": round(seconds, 1), "took": round(time.monotonic() - began, 1),
            "device": _loaded[0], "model": model_name()}
