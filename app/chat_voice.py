"""Native Windows microphone capture with continuous VAD, Talker orchestration, and natural PT-BR TTS."""
from __future__ import annotations

from array import array
import base64
from collections import deque
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import tempfile
import threading
from time import monotonic
import urllib.request
import wave
import zipfile

from chat_config import unprotect_key

_MAX_RECORD_SECONDS = 120
_MAX_LIVE_UTTERANCE_SECONDS = 35
_SAMPLE_RATE = 16000
_CHANNELS = 1
_BITS_PER_SAMPLE = 16
_CHUNK_FRAMES = 1600  # 100ms per buffer
_NUM_BUFFERS = 4
_CALLBACK_EVENT = 0x00050000
_WAVE_MAPPER = 0xFFFFFFFF
_WHDR_DONE = 0x00000001
_PREROLL_CHUNKS = 6  # 600ms before speech onset
_ONSET_CHUNKS = 2    # 200ms sustained above threshold
_SILENCE_CHUNKS = 10 # 1.0s silence triggers auto-send
_MIN_SPEECH_CHUNKS = 3

_PIPER_ZIP_URL = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
_PIPER_ZIP_SHA256 = "f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea"
_PIPER_MODEL_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/edresson/low/pt_BR-edresson-low.onnx"
_PIPER_MODEL_SHA256 = "de4cecee38b30bb1a6378a337af605d59f0c377df702c6a6752870db8991cd84"
_PIPER_CFG_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/edresson/low/pt_BR-edresson-low.onnx.json"
_PIPER_CFG_SHA256 = "f138992d2e777d1e3aa0bbb14c2d324307b0f342c1bcf20978765b3bea506c56"


class _WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


def has_microphone() -> bool:
    if os.name != "nt":
        return False
    try:
        winmm = ctypes.WinDLL("winmm")
        return int(winmm.waveInGetNumDevs()) > 0
    except OSError:
        return False


def _pcm_rms_level(pcm: bytes) -> float:
    if len(pcm) < 2:
        return 0.0
    samples = array("h")
    usable = len(pcm) - (len(pcm) % 2)
    samples.frombytes(pcm[:usable])
    if not samples:
        return 0.0
    sq = sum(s * s for s in samples)
    rms = math.sqrt(sq / len(samples))
    return round(min(1.0, rms / 7500.0), 3)


def pcm_to_wav(pcm: bytes, sample_rate: int = _SAMPLE_RATE, channels: int = _CHANNELS) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


class _WinMicRecorder:
    """Thread-safe Windows waveIn PCM microphone recorder supporting manual and continuous VAD live mode."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active = False
        self._live = False
        self._allow_barge_in = False
        self._paused_for_output = False
        self._barge_in_detected = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._frames = bytearray()
        self._pre_roll: deque[bytes] = deque(maxlen=_PREROLL_CHUNKS)
        self._speech_frames = bytearray()
        self._in_speech = False
        self._onset_hits = 0
        self._silence_hits = 0
        self._speech_chunks = 0
        self._noise_floor = 0.018
        self._utterances: deque[bytes] = deque(maxlen=6)
        self._level = 0.0
        self._started_at = 0.0
        self._speech_started_at = 0.0
        self._error: str | None = None

    def snapshot(self) -> dict:
        with self._lock:
            now = monotonic()
            ref_time = self._speech_started_at if (self._live and self._in_speech) else self._started_at
            ms = int(max(0.0, (now - ref_time) * 1000)) if self._active else 0
            return {
                "recording": self._active,
                "live": self._active and self._live,
                "speakingDetected": self._active and self._live and self._in_speech,
                "utteranceReady": bool(self._utterances),
                "bargeInDetected": self._barge_in_detected,
                "outputPaused": self._paused_for_output,
                "level": self._level if self._active else 0.0,
                "durationMs": ms,
                **({"error": self._error} if self._error else {}),
            }

    def set_output_paused(self, paused: bool):
        with self._lock:
            val = bool(paused)
            if self._paused_for_output == val:
                return
            self._paused_for_output = val
            if val:
                self._onset_hits = 0
                self._silence_hits = 0
                self._barge_in_detected = False
                if self._in_speech:
                    self._in_speech = False
                    self._speech_frames = bytearray()
                    self._speech_chunks = 0
            else:
                self._barge_in_detected = False

    def set_barge_in(self, allow: bool):
        with self._lock:
            self._allow_barge_in = bool(allow)

    def _reset_live_state_locked(self):
        self._pre_roll.clear()
        self._speech_frames = bytearray()
        self._in_speech = False
        self._onset_hits = 0
        self._silence_hits = 0
        self._speech_chunks = 0
        self._noise_floor = 0.018
        self._barge_in_detected = False

    def _finalize_speech_locked(self) -> bool:
        min_bytes = _CHUNK_FRAMES * _CHANNELS * 2 * _MIN_SPEECH_CHUNKS
        if len(self._speech_frames) >= min_bytes:
            self._utterances.append(pcm_to_wav(bytes(self._speech_frames)))
            pushed = True
        else:
            pushed = False
        self._speech_frames = bytearray()
        self._in_speech = False
        self._onset_hits = 0
        self._silence_hits = 0
        self._speech_chunks = 0
        self._pre_roll.clear()
        return pushed

    def _feed_live_chunk(self, chunk: bytes, level: float):
        """Process a 100ms PCM frame for adaptive VAD onset, trailing silence, and optional barge-in."""
        max_live_bytes = _SAMPLE_RATE * 2 * _MAX_LIVE_UTTERANCE_SECONDS
        with self._lock:
            if not self._active or not self._live:
                return
            self._level = level

            if self._paused_for_output:
                if self._allow_barge_in:
                    barge_thresh = max(0.085, self._noise_floor * 3.6)
                    if level >= barge_thresh:
                        self._onset_hits += 1
                        self._pre_roll.append(chunk)
                        if self._onset_hits >= _ONSET_CHUNKS:
                            self._paused_for_output = False
                            self._barge_in_detected = True
                            self._in_speech = True
                            self._speech_started_at = monotonic()
                            self._speech_frames = bytearray(b"".join(self._pre_roll))
                            self._speech_chunks = len(self._pre_roll)
                            self._silence_hits = 0
                    else:
                        self._onset_hits = 0
                        self._pre_roll.append(chunk)
                else:
                    self._pre_roll.append(chunk)
                return

            onset_thresh = max(0.052, self._noise_floor * 2.8)
            keep_thresh = max(0.032, self._noise_floor * 1.85)

            if not self._in_speech:
                self._pre_roll.append(chunk)
                if level >= onset_thresh:
                    self._onset_hits += 1
                    if self._onset_hits >= _ONSET_CHUNKS:
                        self._in_speech = True
                        self._speech_started_at = monotonic()
                        self._speech_frames = bytearray(b"".join(self._pre_roll))
                        self._speech_chunks = len(self._pre_roll)
                        self._silence_hits = 0
                else:
                    self._onset_hits = 0
                    self._noise_floor = max(0.008, min(0.055, self._noise_floor * 0.85 + level * 0.15))
                return

            # Currently inside speech segment.
            self._speech_frames.extend(chunk)
            self._speech_chunks += 1
            if level >= keep_thresh:
                self._silence_hits = 0
            else:
                self._silence_hits += 1

            if self._silence_hits >= _SILENCE_CHUNKS or len(self._speech_frames) >= max_live_bytes:
                self._finalize_speech_locked()

    def take_utterance(self) -> bytes:
        with self._lock:
            self._barge_in_detected = False
            return self._utterances.popleft() if self._utterances else b""

    def flush_utterance(self) -> bytes:
        with self._lock:
            if self._utterances:
                return self._utterances.popleft()
            if self._live and self._in_speech and self._speech_frames:
                self._finalize_speech_locked()
                return self._utterances.popleft() if self._utterances else b""
            return b""

    def start(self):
        self._start_capture(live=False, barge_in=False)

    def start_live(self, *, barge_in: bool = False):
        self._start_capture(live=True, barge_in=barge_in)

    def _start_capture(self, *, live: bool, barge_in: bool):
        if os.name != "nt":
            raise ValueError("A captura de microfone está disponível apenas no Windows.")
        if not has_microphone():
            raise ValueError("Nenhum microfone conectado foi detectado no Windows.")
        with self._lock:
            if self._active:
                self._live = live
                self._allow_barge_in = bool(barge_in)
                return
            self._frames = bytearray()
            self._utterances.clear()
            self._reset_live_state_locked()
            self._live = live
            self._allow_barge_in = bool(barge_in)
            self._paused_for_output = False
            self._level = 0.0
            self._error = None
            self._stop_event.clear()
            self._started_at = monotonic()
            self._speech_started_at = self._started_at
            self._active = True
        ready = threading.Event()
        init_err: list[str] = []

        def worker():
            winmm = ctypes.WinDLL("winmm", use_last_error=True)
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            winmm.waveInOpen.argtypes = (ctypes.POINTER(ctypes.c_void_p), wintypes.UINT, ctypes.POINTER(_WAVEFORMATEX), ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD)
            winmm.waveInOpen.restype = wintypes.UINT
            winmm.waveInPrepareHeader.argtypes = (ctypes.c_void_p, ctypes.POINTER(_WAVEHDR), wintypes.UINT)
            winmm.waveInPrepareHeader.restype = wintypes.UINT
            winmm.waveInUnprepareHeader.argtypes = (ctypes.c_void_p, ctypes.POINTER(_WAVEHDR), wintypes.UINT)
            winmm.waveInUnprepareHeader.restype = wintypes.UINT
            winmm.waveInAddBuffer.argtypes = (ctypes.c_void_p, ctypes.POINTER(_WAVEHDR), wintypes.UINT)
            winmm.waveInAddBuffer.restype = wintypes.UINT
            winmm.waveInStart.argtypes = (ctypes.c_void_p,)
            winmm.waveInStart.restype = wintypes.UINT
            winmm.waveInStop.argtypes = (ctypes.c_void_p,)
            winmm.waveInReset.argtypes = (ctypes.c_void_p,)
            winmm.waveInClose.argtypes = (ctypes.c_void_p,)
            kernel.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
            kernel.CreateEventW.restype = ctypes.c_void_p
            kernel.SetEvent.argtypes = (ctypes.c_void_p,)
            kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, wintypes.DWORD)
            kernel.WaitForSingleObject.restype = wintypes.DWORD
            kernel.CloseHandle.argtypes = (ctypes.c_void_p,)

            event = kernel.CreateEventW(None, False, False, None)
            if not event:
                init_err.append("Não foi possível inicializar o evento de áudio.")
                ready.set()
                return

            hwi = ctypes.c_void_p()
            fmt = _WAVEFORMATEX(1, _CHANNELS, _SAMPLE_RATE, _SAMPLE_RATE * _CHANNELS * 2, _CHANNELS * 2, _BITS_PER_SAMPLE, 0)
            rc = winmm.waveInOpen(ctypes.byref(hwi), _WAVE_MAPPER, ctypes.byref(fmt), int(event), 0, _CALLBACK_EVENT)
            if rc != 0:
                kernel.CloseHandle(event)
                init_err.append("Não foi possível abrir o microfone padrão do Windows.")
                ready.set()
                return

            buf_bytes = _CHUNK_FRAMES * _CHANNELS * 2
            raw_buffers = [(ctypes.c_char * buf_bytes)() for _ in range(_NUM_BUFFERS)]
            headers = []
            try:
                for raw in raw_buffers:
                    hdr = _WAVEHDR(lpData=ctypes.cast(raw, ctypes.c_void_p).value, dwBufferLength=buf_bytes)
                    if winmm.waveInPrepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR)) != 0:
                        raise LookupError("prepare_failed")
                    if winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR)) != 0:
                        raise LookupError("add_failed")
                    headers.append((raw, hdr))
                if winmm.waveInStart(hwi) != 0:
                    raise LookupError("start_failed")
                self._kernel_event = event
                self._kernel_set = kernel.SetEvent
                ready.set()

                max_bytes = _SAMPLE_RATE * 2 * _MAX_RECORD_SECONDS
                while not self._stop_event.is_set():
                    kernel.WaitForSingleObject(event, 120)
                    for raw, hdr in headers:
                        if hdr.dwFlags & _WHDR_DONE:
                            recorded = int(hdr.dwBytesRecorded)
                            if recorded > 0:
                                chunk = bytes(raw[:recorded])
                                level = _pcm_rms_level(chunk)
                                if self._live:
                                    self._feed_live_chunk(chunk, level)
                                else:
                                    with self._lock:
                                        if len(self._frames) < max_bytes:
                                            self._frames.extend(chunk[: max_bytes - len(self._frames)])
                                        self._level = level
                            hdr.dwFlags &= ~_WHDR_DONE
                            hdr.dwBytesRecorded = 0
                            if not self._stop_event.is_set():
                                winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR))
                    if not self._live:
                        with self._lock:
                            if len(self._frames) >= max_bytes:
                                break
            except Exception:
                init_err.append("Erro durante a gravação do microfone.")
                ready.set()
            finally:
                try:
                    winmm.waveInStop(hwi)
                    winmm.waveInReset(hwi)
                except Exception:
                    pass
                for _raw, hdr in headers:
                    try:
                        winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(_WAVEHDR))
                    except Exception:
                        pass
                try:
                    winmm.waveInClose(hwi)
                except Exception:
                    pass
                self._kernel_event = None
                kernel.CloseHandle(event)

        self._kernel_event = None
        self._kernel_set = None
        t = threading.Thread(target=worker, name="obscure-mic", daemon=True)
        self._thread = t
        t.start()
        ready.wait(timeout=3.0)
        if init_err:
            with self._lock:
                self._active = False
                self._error = init_err[0]
            raise ValueError(init_err[0])

    def _wake(self):
        ev = getattr(self, "_kernel_event", None)
        setter = getattr(self, "_kernel_set", None)
        if ev and callable(setter):
            try:
                setter(ev)
            except Exception:
                pass

    def stop(self) -> bytes:
        with self._lock:
            if not self._active:
                return b""
            t = self._thread
        self._stop_event.set()
        self._wake()
        if t is not None:
            t.join(timeout=2.5)
        with self._lock:
            self._active = False
            self._live = False
            self._paused_for_output = False
            self._level = 0.0
            pcm = bytes(self._frames)
            if not pcm and self._utterances:
                wav_ready = self._utterances.popleft()
                self._frames = bytearray()
                self._reset_live_state_locked()
                self._thread = None
                return wav_ready
            self._frames = bytearray()
            self._utterances.clear()
            self._reset_live_state_locked()
            self._thread = None
        if len(pcm) < 1600:
            return b""
        return pcm_to_wav(pcm)

    def cancel(self) -> bool:
        with self._lock:
            was = self._active
        self._stop_event.set()
        self._wake()
        t = self._thread
        if t is not None:
            t.join(timeout=2.0)
        with self._lock:
            self._active = False
            self._live = False
            self._paused_for_output = False
            self._level = 0.0
            self._frames = bytearray()
            self._utterances.clear()
            self._reset_live_state_locked()
            self._thread = None
        return was


def speech_plain_text(markdown_text: str) -> str:
    """Turn Markdown AI answers into clean speakable prose."""
    text = str(markdown_text or "").strip()
    if not text:
        return ""
    text = re.sub(r"```[\s\S]*?```", " Veja o código gerado na tela. ", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_~]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 850:
        cut = text[:850]
        last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        if last_dot > 250:
            cut = cut[: last_dot + 1]
        text = cut.strip() + " Confira os detalhes completos na tela."
    return text


def _safe_extract_zip(zip_path: Path, dest_dir: Path):
    base = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError("Arquivo compactado contém symlink não permitido.")
            name = info.filename.replace("\\", "/")
            if not name or name.startswith("/") or ":" in name.split("/", 1)[0]:
                raise ValueError("Caminho inválido no pacote de voz.")
            target = (base / name).resolve()
            if target != base and base not in target.parents:
                raise ValueError("Pacote de voz tentou gravar fora da pasta.")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)


class PiperVoiceManager:
    """Downloads, verifies (SHA-256), and runs open-source Piper neural PT-BR TTS in user storage."""

    def __init__(self, root_dir: Path):
        self._dir = Path(root_dir)
        self._lock = threading.Lock()
        self._installing = False
        self._error: str | None = None

    def _paths(self) -> tuple[Path, Path, Path, Path]:
        exe = self._dir / "bin" / "piper" / "piper.exe"
        espeak = self._dir / "bin" / "piper" / "espeak-ng-data"
        if not exe.is_file():
            found_exe = next(self._dir.glob("bin/**/piper.exe"), None) if self._dir.is_dir() else None
            if found_exe:
                exe = found_exe
                espeak = found_exe.parent / "espeak-ng-data"
        model = self._dir / "pt_BR-edresson-low.onnx"
        cfg = self._dir / "pt_BR-edresson-low.onnx.json"
        return exe, espeak, model, cfg

    def is_installed(self) -> bool:
        if os.name != "nt":
            return False
        exe, espeak, model, cfg = self._paths()
        return exe.is_file() and espeak.is_dir() and model.is_file() and cfg.is_file()

    def status(self) -> dict:
        with self._lock:
            return {
                "installed": self.is_installed(),
                "installing": self._installing,
                **({"error": self._error} if self._error else {}),
            }

    @staticmethod
    def _download_verified(url: str, dest: Path, expected_sha256: str):
        req = urllib.request.Request(url, headers={"User-Agent": "ObscureIDE/0.6.9"})
        ctx = ssl.create_default_context()
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=60, context=ctx) as resp, dest.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                h.update(chunk)
                out.write(chunk)
        if h.hexdigest().lower() != expected_sha256.lower():
            raise ValueError("Falha de integridade SHA-256 no pacote de voz PT-BR.")

    def install(self) -> dict:
        if os.name != "nt":
            raise ValueError("A voz PT-BR local está disponível apenas no Windows.")
        with self._lock:
            if self.is_installed():
                return self.status()
            if self._installing:
                return self.status()
            self._installing = True
            self._error = None
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self._dir) as td:
                td_path = Path(td)
                zpath = td_path / "piper.zip"
                mpath = td_path / "model.onnx"
                cpath = td_path / "model.onnx.json"
                self._download_verified(_PIPER_ZIP_URL, zpath, _PIPER_ZIP_SHA256)
                self._download_verified(_PIPER_MODEL_URL, mpath, _PIPER_MODEL_SHA256)
                self._download_verified(_PIPER_CFG_URL, cpath, _PIPER_CFG_SHA256)
                stage_bin = td_path / "bin"
                _safe_extract_zip(zpath, stage_bin)
                if not next(stage_bin.rglob("piper.exe"), None):
                    raise ValueError("Executável Piper não encontrado no pacote baixado.")
                target_bin = self._dir / "bin"
                if target_bin.exists():
                    shutil.rmtree(target_bin, ignore_errors=True)
                shutil.move(str(stage_bin), str(target_bin))
                os.replace(mpath, self._dir / "pt_BR-edresson-low.onnx")
                os.replace(cpath, self._dir / "pt_BR-edresson-low.onnx.json")
            return self.status()
        except Exception as exc:
            msg = str(exc) if isinstance(exc, ValueError) else "Não foi possível baixar a voz natural PT-BR."
            with self._lock:
                self._error = msg
            raise ValueError(msg) from None
        finally:
            with self._lock:
                self._installing = False

    def start_background_install(self) -> bool:
        if os.name != "nt" or self.is_installed():
            return False
        with self._lock:
            if self._installing:
                return False

        def runner():
            try:
                self.install()
            except Exception:
                pass

        threading.Thread(target=runner, name="obscure-piper-install", daemon=True).start()
        return True

    def synthesize_wav(self, spoken_text: str) -> dict | None:
        if not self.is_installed() or not spoken_text.strip():
            return None
        exe, espeak, model, cfg = self._paths()
        with tempfile.TemporaryDirectory() as td:
            out_wav = Path(td) / "reply.wav"
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [
                    str(exe),
                    "--model", str(model),
                    "--config", str(cfg),
                    "--espeak_data", str(espeak),
                    "--output_file", str(out_wav),
                ],
                input=spoken_text[:1000].encode("utf-8"),
                capture_output=True,
                timeout=20,
                creationflags=flags,
            )
            if proc.returncode != 0 or not out_wav.is_file():
                return None
            raw = out_wav.read_bytes()
            if not raw:
                return None
            return {
                "audioBase64": base64.b64encode(raw).decode("ascii"),
                "mimeType": "audio/wav",
                "text": spoken_text,
                "voice": "Piper Edresson (PT-BR)",
                "lang": "pt-BR",
            }


def _resolve_openai_api_key(config) -> str | None:
    env_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if env_key:
        return env_key
    if config is None:
        return None
    try:
        rows = config.read().get("providers") or []
    except ValueError:
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = str(row.get("base_url") or "").strip().lower()
        if url.startswith("https://api.openai.com"):
            try:
                key = unprotect_key(row.get("protected_key"))
            except ValueError:
                key = None
            if isinstance(key, str) and key.strip():
                return key.strip()
    return None


def _openai_tts_wav(spoken_text: str, api_key: str) -> dict | None:
    if not spoken_text.strip() or not api_key:
        return None
    body = json.dumps({
        "model": "gpt-4o-mini-tts",
        "input": spoken_text[:1000],
        "voice": "coral",
        "response_format": "wav",
    }, ensure_ascii=False).encode("utf-8")
    conn = http.client.HTTPSConnection("api.openai.com", timeout=15, context=ssl.create_default_context())
    try:
        conn.request(
            "POST",
            "/v1/audio/speech",
            body=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        resp = conn.getresponse()
        raw = resp.read(8 * 1024 * 1024)
        if resp.status != 200 or not raw:
            return None
        return {
            "audioBase64": base64.b64encode(raw).decode("ascii"),
            "mimeType": "audio/wav",
            "text": spoken_text,
            "voice": "OpenAI Coral",
            "lang": "pt-BR",
        }
    except (OSError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def _windows_tts_wav(spoken_text: str, *, locale: str = "pt-BR") -> dict:
    if os.name != "nt":
        raise ValueError("A leitura por voz nativa requer Windows.")
    if not spoken_text.strip():
        return {"audioBase64": "", "mimeType": "audio/wav", "text": "", "voice": ""}
    want_prefix = "pt" if str(locale).lower().startswith("pt") else str(locale or "en").split("-")[0].lower()
    with tempfile.TemporaryDirectory() as td:
        out_wav = Path(td) / "reply.wav"
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$txt = [Console]::In.ReadToEnd().Trim(); "
            "if (-not $txt) { exit 0 }; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$want = $env:OBSCURE_TTS_LANG; "
            "$pick = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $want } | Select-Object -First 1; "
            "if ($pick) { $s.SelectVoice($pick.VoiceInfo.Name) }; "
            "$s.Rate = 1; "
            "$s.SetOutputToWaveFile($env:OBSCURE_TTS_OUT); "
            "$s.Speak($txt); "
            "$chosen = $s.Voice; "
            "$s.Dispose(); "
            "Write-Output ($chosen.Name + '|' + $chosen.Culture.Name)"
        )
        env = dict(os.environ, OBSCURE_TTS_LANG=want_prefix, OBSCURE_TTS_OUT=str(out_wav))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            input=spoken_text[:1000],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=25,
            creationflags=flags,
        )
        if proc.returncode != 0 or not out_wav.is_file():
            raise ValueError("Não foi possível sintetizar a resposta em áudio.")
        raw = out_wav.read_bytes()
        meta = (proc.stdout or "").strip().splitlines()[-1] if (proc.stdout or "").strip() else ""
        vname, _, vlang = meta.partition("|")
        return {
            "audioBase64": base64.b64encode(raw).decode("ascii"),
            "mimeType": "audio/wav",
            "text": spoken_text,
            "voice": vname.strip(),
            "lang": vlang.strip(),
        }


def _windows_stt_wav(wav_bytes: bytes, *, locale: str = "en-US") -> str:
    if os.name != "nt" or not wav_bytes:
        return ""
    want = "pt" if str(locale).lower().startswith("pt") else str(locale or "en").split("-")[0].lower()
    with tempfile.TemporaryDirectory() as td:
        in_wav = Path(td) / "mic.wav"
        in_wav.write_bytes(wav_bytes)
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$want = $env:OBSCURE_STT_LANG; "
            "$info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.TwoLetterISOLanguageName -eq $want } | Select-Object -First 1; "
            "if (-not $info) { exit 3 }; "
            "$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info); "
            "$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
            "$rec.SetInputToWaveFile($env:OBSCURE_STT_IN); "
            "$out = @(); "
            "while ($true) { $r = $rec.Recognize(); if ($null -eq $r) { break }; if ($r.Text) { $out += $r.Text } }; "
            "$rec.Dispose(); "
            "Write-Output ($out -join ' ')"
        )
        env = dict(os.environ, OBSCURE_STT_LANG=want, OBSCURE_STT_IN=str(in_wav))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=25,
            creationflags=flags,
        )
        if proc.returncode == 3 or proc.returncode != 0:
            return ""
        return (proc.stdout or "").strip()


class ChatVoiceController:
    """Coordinates live VAD mic capture, Talker turn routing, Codex/Antigravity STT, and natural TTS."""

    def __init__(
        self,
        config,
        antigravity,
        codex,
        *,
        recorder=None,
        tts_fn=_windows_tts_wav,
        stt_fn=_windows_stt_wav,
        piper: PiperVoiceManager | None = None,
        openai_tts_fn=_openai_tts_wav,
    ):
        self._config = config
        self._antigravity = antigravity
        self._codex = codex
        self._recorder = recorder or _WinMicRecorder()
        self._tts_fn = tts_fn
        self._stt_fn = stt_fn
        self._openai_tts_fn = openai_tts_fn
        self._piper = piper if piper is not None else PiperVoiceManager(Path(config.directory) / "voice" / "piper")

    def _settings(self) -> dict:
        try:
            voice = self._config.read().get("voice")
            if isinstance(voice, dict):
                return {
                    "engine": voice.get("engine") if voice.get("engine") in ("antigravity", "codex") else "antigravity",
                    "mode": voice.get("mode") if voice.get("mode") in ("conversation", "dictation") else "conversation",
                    "speak": voice.get("speak", True) is True,
                    "bargeIn": voice.get("bargeIn", False) is True,
                }
        except ValueError:
            pass
        return {"engine": "antigravity", "mode": "conversation", "speak": True, "bargeIn": False}

    def status(self) -> dict:
        ag_on = bool(self._antigravity and self._antigravity.status().get("connected"))
        cx_on = bool(self._codex and self._codex.status().get("connected"))
        has_api_key = bool(_resolve_openai_api_key(self._config))
        rec = self._recorder.snapshot()
        piper_st = self._piper.status() if self._piper else {"installed": False, "installing": False}
        return {
            "supported": os.name == "nt",
            "hasMic": has_microphone(),
            **rec,
            "settings": self._settings(),
            "engines": {"antigravity": ag_on, "codex": cx_on},
            "realtimeCodexAvailable": cx_on and has_api_key,
            "ptVoiceAvailable": bool(piper_st.get("installed") or has_api_key),
            "ptVoiceInstalled": bool(piper_st.get("installed")),
            "ptVoiceInstalling": bool(piper_st.get("installing")),
            **({"ptVoiceError": piper_st["error"]} if piper_st.get("error") else {}),
        }

    def set_settings(
        self,
        *,
        engine: str | None = None,
        mode: str | None = None,
        speak: bool | None = None,
        barge_in: bool | None = None,
    ) -> dict:
        self._config.set_voice_settings(engine=engine, mode=mode, speak=speak, barge_in=barge_in)
        if barge_in is not None and hasattr(self._recorder, "set_barge_in"):
            self._recorder.set_barge_in(barge_in)
        return self.status()

    def start(self, *, live: bool = False, auto_prepare_ptbr: bool = False) -> dict:
        cfg = self._settings()
        if live and hasattr(self._recorder, "start_live"):
            self._recorder.start_live(barge_in=cfg["bargeIn"])
        else:
            self._recorder.start()
        if live and self._antigravity and hasattr(self._antigravity, "warm_voice"):
            threading.Thread(target=self._antigravity.warm_voice, name="obscure-voice-warm", daemon=True).start()
        if live and auto_prepare_ptbr and self._piper and not self._piper.is_installed() and not _resolve_openai_api_key(self._config):
            self._piper.start_background_install()
        return self.status()

    def cancel(self) -> bool:
        return self._recorder.cancel()

    def set_output_paused(self, paused: bool) -> dict:
        if hasattr(self._recorder, "set_output_paused"):
            self._recorder.set_output_paused(paused)
        return self.status()

    def flush_live(self) -> bool:
        if hasattr(self._recorder, "flush_utterance"):
            return bool(self._recorder.flush_utterance())
        return False

    def install_natural_voice(self) -> dict:
        if self._piper:
            self._piper.install()
        return self.status()

    def _synthesize_reply(self, spoken_text: str, *, locale: str = "pt-BR") -> dict:
        plain = speech_plain_text(spoken_text)
        if not plain:
            return {"audioBase64": "", "mimeType": "audio/wav", "text": ""}
        api_key = _resolve_openai_api_key(self._config)
        if api_key and self._openai_tts_fn:
            oa = self._openai_tts_fn(plain, api_key)
            if isinstance(oa, dict) and oa.get("audioBase64"):
                return oa
        if str(locale).lower().startswith("pt") and self._piper and self._piper.is_installed():
            pip_res = self._piper.synthesize_wav(plain)
            if isinstance(pip_res, dict) and pip_res.get("audioBase64"):
                return pip_res
        return self._tts_fn(plain, locale=locale)

    def stop_and_transcribe(self, *, locale: str = "pt-BR", engine: str | None = None, wav_bytes: bytes | None = None) -> dict:
        wav_data = wav_bytes if wav_bytes is not None else self._recorder.stop()
        if not wav_data:
            return {"text": "", "silent": True, "engine": engine or self._settings()["engine"]}
        cfg = self._settings()
        chosen = engine if engine in ("antigravity", "codex") else cfg["engine"]
        ag_on = bool(self._antigravity and self._antigravity.status().get("connected"))
        cx_on = bool(self._codex and self._codex.status().get("connected"))

        if chosen == "antigravity":
            if not ag_on:
                raise ValueError("Conecte sua conta Antigravity em Configurações → Conexões para usar o Voice Mode do Antigravity.")
            text = self._antigravity.transcribe_audio(wav_data, locale=locale)
            return {"text": text, "silent": not bool(text), "engine": "antigravity", "sttProvider": "antigravity"}

        if not cx_on:
            raise ValueError("Conecte sua conta Codex em Configurações → Conexões para usar o modo de voz com o Codex.")

        has_api_key = bool(_resolve_openai_api_key(self._config))
        if has_api_key and hasattr(self._codex, "realtime_transcribe_wav"):
            try:
                rt = self._codex.realtime_transcribe_wav(wav_data, locale=locale)
                if rt.get("text"):
                    return {
                        "text": rt["text"],
                        "silent": False,
                        "engine": "codex",
                        "sttProvider": "codex-realtime",
                        **({"replyText": rt["replyText"]} if rt.get("replyText") else {}),
                        **({"replyAudioBase64": rt["replyAudioBase64"], "replyMimeType": "audio/wav"} if rt.get("replyAudioBase64") else {}),
                    }
            except Exception:
                pass

        local_text = self._stt_fn(wav_data, locale=locale)
        if local_text:
            return {"text": local_text, "silent": False, "engine": "codex", "sttProvider": "windows-speech"}
        if ag_on:
            text = self._antigravity.transcribe_audio(wav_data, locale=locale)
            return {"text": text, "silent": not bool(text), "engine": "codex", "sttProvider": "antigravity"}

        raise ValueError(
            "O Realtime nativo do Codex exige OPENAI_API_KEY; sem API key, conecte também o Antigravity Voice para transcrever português ou altere o motor de voz."
        )

    def live_turn(
        self,
        *,
        locale: str = "pt-BR",
        engine: str | None = None,
        context: dict | None = None,
        flush: bool = False,
        wav_bytes: bytes | None = None,
    ) -> dict:
        """Harvest the next completed VAD utterance and run an immediate Talker turn with inline TTS."""
        if wav_bytes is not None:
            wav_data = wav_bytes
        elif hasattr(self._recorder, "take_utterance"):
            wav_data = self._recorder.take_utterance()
            if not wav_data and flush and hasattr(self._recorder, "flush_utterance"):
                wav_data = self._recorder.flush_utterance()
        else:
            wav_data = self._recorder.stop()

        cfg = self._settings()
        chosen = engine if engine in ("antigravity", "codex") else cfg["engine"]
        if not wav_data:
            return {"heard": "", "speak": "", "intent": "silence", "taskPrompt": "", "silent": True, "engine": chosen}

        ag_on = bool(self._antigravity and self._antigravity.status().get("connected"))
        cx_on = bool(self._codex and self._codex.status().get("connected"))
        has_api_key = bool(_resolve_openai_api_key(self._config))

        result: dict | None = None
        if chosen == "codex":
            if not cx_on:
                raise ValueError("Conecte sua conta Codex em Configurações → Conexões para usar o modo de voz com o Codex.")
            if has_api_key and hasattr(self._codex, "realtime_transcribe_wav"):
                try:
                    rt = self._codex.realtime_transcribe_wav(wav_data, locale=locale, output_modality="audio")
                    heard = str(rt.get("text") or "").strip()
                    reply_txt = str(rt.get("replyText") or "").strip()
                    if heard:
                        result = {
                            "heard": heard,
                            "speak": reply_txt,
                            "intent": "reply" if reply_txt else "task",
                            "taskPrompt": "" if reply_txt else heard,
                            "engine": "codex",
                            "sttProvider": "codex-realtime",
                            **({"speech": {
                                "audioBase64": rt["replyAudioBase64"],
                                "mimeType": "audio/wav",
                                "text": reply_txt,
                                "voice": "Codex Realtime",
                                "lang": locale,
                            }} if rt.get("replyAudioBase64") else {}),
                        }
                except Exception:
                    result = None
            if result is None and ag_on and hasattr(self._antigravity, "voice_turn"):
                vt = self._antigravity.voice_turn(wav_data, locale=locale, context=context)
                result = {**vt, "engine": "codex", "sttProvider": "antigravity-talker"}
        else:
            if not ag_on:
                raise ValueError("Conecte sua conta Antigravity em Configurações → Conexões para usar o Voice Mode do Antigravity.")
            if hasattr(self._antigravity, "voice_turn"):
                vt = self._antigravity.voice_turn(wav_data, locale=locale, context=context)
                result = {**vt, "engine": "antigravity", "sttProvider": "antigravity-talker"}

        if result is None:
            tr = self.stop_and_transcribe(locale=locale, engine=chosen, wav_bytes=wav_data)
            heard = str(tr.get("text") or "").strip()
            result = {
                "heard": heard,
                "speak": "",
                "intent": "task" if heard else "silence",
                "taskPrompt": heard,
                "engine": chosen,
                "sttProvider": tr.get("sttProvider", ""),
            }

        result["silent"] = result.get("intent") == "silence" or not (result.get("heard") or result.get("speak"))
        if not result["silent"] and cfg["speak"] and result.get("speak") and "speech" not in result:
            try:
                result["speech"] = self._synthesize_reply(result["speak"], locale=locale)
            except ValueError:
                pass
        return result

    def speak(self, text: str, *, locale: str = "pt-BR", summarize: bool = False) -> dict:
        raw = str(text or "").strip()
        if not raw:
            return {"audioBase64": "", "mimeType": "audio/wav", "text": ""}
        target_text = raw
        if summarize and len(raw) > 340 and self._antigravity and self._antigravity.status().get("connected") and hasattr(self._antigravity, "summarize_for_speech"):
            try:
                cond = self._antigravity.summarize_for_speech(raw, locale=locale)
                if cond:
                    target_text = cond
            except Exception:
                pass
        return self._synthesize_reply(target_text, locale=locale)
