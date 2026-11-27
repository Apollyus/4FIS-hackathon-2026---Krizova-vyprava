"""Zapne diktování hlasem: doinstaluje knihovny a stáhne model pro přepis řeči. Windows, macOS i Linux.

    python scripts/setup_speech.py                    # model large-v3-turbo (asi 1,6 GB)
    python scripts/setup_speech.py --model small      # menší a rychlejší na slabším počítači (asi 0,5 GB)

Spouštět pythonem z .venv. Knihovny NVIDIA se doinstalují jen tam, kde je karta NVIDIA (na Macu nikdy).
Po prvním stažení funguje přepis bez internetu.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def pip(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "pip", "install", *args], check=True)


def has_nvidia() -> bool:
    if sys.platform == "darwin" or not shutil.which("nvidia-smi"):
        return False
    return subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Zapne diktování hlasem (lokální přepis řeči).")
    parser.add_argument("--model", help="velikost modelu (large-v3-turbo, small, medium…); výchozí z S2D_STT_MODEL")
    parser.add_argument("--cpu-only", action="store_true", help="neinstalovat knihovny NVIDIA")
    args = parser.parse_args()

    print("1/3 Knihovny pro přepis řeči…", flush=True)
    pip("-r", str(ROOT / "requirements-speech.txt"))
    if has_nvidia() and not args.cpu_only:
        print("2/3 Našla se karta NVIDIA, doinstaluji knihovny CUDA…", flush=True)
        pip("nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10")
    else:
        print("2/3 Přepis poběží na procesoru (knihovny NVIDIA nejsou potřeba).")

    from story2data import speech

    name = args.model or speech.model_name()
    target = speech.model_path(name)
    if (target / "model.bin").exists():
        print(f"3/3 Model {name} už je stažený: {target}")
    else:
        print(f"3/3 Stahuji model {name} do {target}…", flush=True)
        from faster_whisper import download_model
        download_model(name, output_dir=str(target))
    if args.model and args.model != speech.model_name():
        print(f"Aby se model {name} používal, přidejte do .env řádek: S2D_STT_MODEL={name}")
    print("Hotovo. Restartujte backend.")


if __name__ == "__main__":
    main()
