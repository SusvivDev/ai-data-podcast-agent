#!/usr/bin/env python3
"""Convierte un guion a dos voces en MP3 con Kokoro, en local y sin gastar tokens.

  python voz.py guion.txt lexicon.yaml salida.mp3

El guion lleva una intervención por línea: «LUCIA: texto» o «PABLO: texto».
Se genera frase a frase, así que no se corta aunque sea largo.
"""
import re, subprocess, sys, urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
import yaml

VOCES = {"LUCIA": "ef_dora", "PABLO": "em_alex"}
PAUSA_TURNO, PAUSA_FRASE = 0.5, 0.25
VELOCIDAD = 0.9  # a 1.0 va a unas 200 palabras por minuto, demasiado para explicar
HF = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/"
CACHE = Path.home() / ".cache" / "kokoro-podcast"

def modelo():
    from kokoro_onnx import Kokoro
    CACHE.mkdir(parents=True, exist_ok=True)
    for f in ["onnx/model.onnx", *(f"voices/{v}.bin" for v in VOCES.values())]:
        if not (d := CACHE / Path(f).name).exists():
            tmp = d.with_suffix(".tmp")
            urllib.request.urlretrieve(HF + f, tmp)
            tmp.rename(d)
    with open(CACHE / "voices.bin", "wb") as fh:
        np.savez(fh, **{v: np.fromfile(CACHE / f"{v}.bin", dtype=np.float32).reshape(-1, 1, 256) for v in VOCES.values()})
    return Kokoro(str(CACHE / "model.onnx"), str(CACHE / "voices.bin"))

def leer_guion(texto):
    turnos = []
    for n, l in enumerate(texto.splitlines(), 1):
        if not l.strip():
            continue
        quien, sep, dice = l.partition(":")
        if not sep or quien.strip() not in VOCES:
            sys.exit(f"línea {n}: tiene que empezar por LUCIA: o PABLO:")
        turnos.append((quien.strip(), dice.strip()))
    return turnos

def pronunciar(texto, lexicon):
    for t in sorted(lexicon, key=len, reverse=True):  # primero los más largos
        texto = re.sub(rf"(?<!\w){re.escape(t)}(?!\w)", lexicon[t], texto)
    return texto

def sin_resolver(turnos, lexicon):
    """Siglas y cifras que el motor leería mal: hay que añadirlas al diccionario o escribirlas en letra."""
    todo = " ".join(pronunciar(d, lexicon) for _, d in turnos)
    return sorted(set(re.findall(r"\b[A-Z]{2,}\b|\d+", todo)))

def main(guion, lexicon, salida):
    lex = yaml.safe_load(Path(lexicon).read_text(encoding="utf-8")) or {}
    turnos = leer_guion(Path(guion).read_text(encoding="utf-8"))
    if malas := sin_resolver(turnos, lex):
        sys.exit("Sin pronunciación: " + ", ".join(malas))
    k, trozos = modelo(), []
    for quien, dice in turnos:
        for frase in re.split(r"(?<=[.!?…])\s+", pronunciar(dice, lex)):
            audio, hz = k.create(frase, voice=VOCES[quien], speed=VELOCIDAD, lang="es")
            trozos += [audio, np.zeros(int(hz * PAUSA_FRASE), dtype=np.float32)]
        trozos.append(np.zeros(int(hz * (PAUSA_TURNO - PAUSA_FRASE)), dtype=np.float32))
    audio = np.concatenate(trozos)
    wav = Path(salida).with_suffix(".wav")
    sf.write(wav, audio, hz)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-16:TP=-1.5",
                    "-ar", "44100", "-b:a", "96k", str(salida)], check=True)
    wav.unlink()
    print(f"{len(turnos)} intervenciones, {len(audio) / hz / 60:.1f} minutos")

if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
