"""Распознаватель речи для Yukogram — запускается отдельным процессом (см. stt.py).

    python stt_worker.py --lib <папка библиотек> --model <папка модели> --audio <файл>  → {"text", "lang", "dur"}
    python stt_worker.py --lib … --model … --check                                     → {"ok": true}

Отдельный процесс — чтобы падение нативной библиотеки (ctranslate2, FFmpeg) не уронило Yukogram.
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


def video_frames(path: str, count: int, side: int) -> tuple[list[dict], float, bool]:
    """Кадры, равномерно по ролику, — JPEG (base64) не больше side по большей стороне.

    Возвращает (кадры [{"t", "jpeg"}], длительность в секундах, есть ли звуковая дорожка).
    JPEG кодирует сам PyAV (кодек mjpeg) — без Pillow."""
    import base64

    import av
    frames: list[dict] = []
    with av.open(path) as c:
        vs = next((s for s in c.streams if s.type == "video"), None)
        has_audio = any(s.type == "audio" for s in c.streams)
        dur = float(c.duration / 1_000_000) if c.duration else 0.0
        if vs is None:
            return [], dur, has_audio
        if not dur and vs.duration and vs.time_base:
            dur = float(vs.duration * vs.time_base)
        marks = [dur * (i + 0.5) / count for i in range(count)] if dur > 0 else [0.0]
        enc = None
        for mark in marks:
            if dur > 0 and vs.time_base:
                c.seek(int(mark / vs.time_base), stream=vs, backward=True, any_frame=False)
            frame = None
            for f in c.decode(video=0):  # от ключевого кадра — до нужного момента
                frame = f
                if f.time is None or f.time >= mark - 0.05:
                    break
            if frame is None:
                continue
            k = min(1.0, side / max(frame.width, frame.height))
            w, h = max(2, int(frame.width * k) // 2 * 2), max(2, int(frame.height * k) // 2 * 2)
            if enc is None:
                enc = av.CodecContext.create("mjpeg", "w")
                enc.width, enc.height, enc.pix_fmt = w, h, "yuvj420p"
                enc.time_base = vs.time_base or __import__("fractions").Fraction(1, 25)
            img = frame.reformat(width=enc.width, height=enc.height, format="yuvj420p")
            data = b"".join(bytes(p) for p in enc.encode(img))
            if data:
                frames.append({"t": round(float(frame.time or mark), 1), "jpeg": base64.b64encode(data).decode()})
    return frames, dur, has_audio


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--audio", default="")
    ap.add_argument("--video", default="")
    ap.add_argument("--frames", type=int, default=4)
    ap.add_argument("--side", type=int, default=768)
    ap.add_argument("--speech", action="store_true", help="для --video: ещё и расшифровать речь")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    a = ap.parse_args()
    sys.path.insert(0, a.lib)
    os.environ["HF_HUB_OFFLINE"] = "1"  # никаких скачиваний отсюда
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    try:
        if a.video:  # видео: кадры, а если просили и есть звук — речь
            frames, dur, has_audio = video_frames(a.video, max(1, min(8, a.frames)), a.side)
            out = {"frames": frames, "dur": round(dur, 1), "audio": has_audio, "text": "", "lang": ""}
            if a.speech and has_audio:
                audio = load_audio(a.video)
                if len(audio):
                    from faster_whisper import WhisperModel
                    threads = a.threads or max(1, min(8, (os.cpu_count() or 4) // 2))
                    model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=threads)
                    segments, info = model.transcribe(audio, beam_size=5, vad_filter=False,
                                                      condition_on_previous_text=False)
                    out["text"] = " ".join(s.text.strip() for s in segments).strip()
                    out["lang"] = info.language
            print(json.dumps(out, ensure_ascii=False))
            return 0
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
    except Exception as e:  # всё, что пошло не так, — одной строкой JSON, Yukogram покажет понятную ошибку
        print(json.dumps({"error": f"{type(e).__name__}: {e}"[:500]}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
