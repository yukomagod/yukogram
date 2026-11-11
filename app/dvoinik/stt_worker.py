"""Распознаватель речи для Двойника — запускается отдельным процессом (см. stt.py).

    python stt_worker.py --lib <папка библиотек> --model <папка модели> --audio <файл>  → {"text", "lang", "dur"}
    python stt_worker.py --lib … --model … --check                                     → {"ok": true}

Отдельный процесс — чтобы падение нативной библиотеки (ctranslate2, FFmpeg) не уронило Двойника.
Печатает одну строку JSON. Ничего не скачивает: модель и библиотеки уже лежат на диске.
"""
import argparse
import json
import os
import sys


def load_audio(path: str, rate: int = 16000):
    """Звук из файла (ogg/opus голосовых, mp4 кружков, wav, mp3…) → моно float32 16 кГц.

    Сами, через PyAV: в faster-whisper 1.2.1 чтение файла вызывает av.open со старым параметром
    metadata_errors, которого в новых PyAV уже нет, — а готовый массив модель берёт без него."""
    import av
    import numpy as np
    resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
    chunks = []
    with av.open(path) as container:
        for frame in container.decode(audio=0):
            for f in resampler.resample(frame):
                chunks.append(f.to_ndarray().reshape(-1))
        for f in resampler.resample(None):  # остаток в ресемплере
            chunks.append(f.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--audio", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    a = ap.parse_args()
    sys.path.insert(0, a.lib)
    os.environ["HF_HUB_OFFLINE"] = "1"  # никаких скачиваний отсюда
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    try:
        from faster_whisper import WhisperModel
        threads = a.threads or max(1, min(8, (os.cpu_count() or 4) // 2))
        model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=threads)
        if a.check:
            print(json.dumps({"ok": True}))
            return 0
        audio = load_audio(a.audio)
        if not len(audio):
            print(json.dumps({"text": "", "lang": "", "dur": 0}))
            return 0
        segments, info = model.transcribe(audio, beam_size=5, vad_filter=False,
                                          condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segments).strip()
        print(json.dumps({"text": text, "lang": info.language, "dur": round(float(info.duration or 0), 1)},
                         ensure_ascii=False))
        return 0
    except Exception as e:  # всё, что пошло не так, — одной строкой JSON, Двойник покажет понятную ошибку
        print(json.dumps({"error": f"{type(e).__name__}: {e}"[:500]}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
