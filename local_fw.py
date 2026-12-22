#!/usr/bin/env python3
"""Transcrição local com faster-whisper. O zap.py chama este arquivo dentro do .venv; não rode direto.

  local_fw.py <audio> <modelo> <pasta_modelos>          transcreve e imprime o texto
  local_fw.py --baixar <modelo> <pasta_modelos>         só baixa o modelo

O áudio é decodificado pelo PyAV (ffmpeg embutido no pacote): não precisa de ffmpeg instalado.
"""
import sys
import time

import av
import numpy as np
from faster_whisper import WhisperModel


def decodificar(arq, sr=16000):
    with av.open(arq) as c:
        res = av.AudioResampler(format="s16", layout="mono", rate=sr)
        partes = []
        for frame in c.decode(c.streams.audio[0]):
            for f in res.resample(frame):
                partes.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None):
            partes.append(f.to_ndarray().reshape(-1))
    if not partes:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(partes).astype(np.float32) / 32768.0


def main():
    if sys.argv[1] == "--baixar":
        modelo, pasta = sys.argv[2], sys.argv[3]
        t = time.time()
        WhisperModel(modelo, device="cpu", compute_type="int8", download_root=pasta)
        print(f"modelo {modelo} pronto em {pasta} ({time.time() - t:.0f}s)")
        return
    arq, modelo, pasta = sys.argv[1], sys.argv[2], sys.argv[3]
    audio = decodificar(arq)
    if len(audio) < sr_min():
        print("")
        return
    m = WhisperModel(modelo, device="cpu", compute_type="int8", download_root=pasta)
    segs, _ = m.transcribe(audio, language="pt", beam_size=5, vad_filter=True)
    print(" ".join(s.text.strip() for s in segs).strip())


def sr_min():
    return 16000 // 4  # menos de 0,25 s de áudio: nada a transcrever


if __name__ == "__main__":
    main()
