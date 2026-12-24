# -*- coding: utf-8 -*-
"""
Kokoro 离线 TTS 引擎（单例，全局只加载一次模型）—— 本项目（LLM 应用）自带、可独立部署。

要点（kokoro 0.9.4 真实 API，本机实测）：
  - 离线加载：KModel(config, model) 读本地文件；音色传本地 .pt 路径；
    HF_HUB_OFFLINE=1 禁止联网。
  - 中文过滤：misaki 英文 G2P 会把每个中文字念成 "Chinese letter"，
    故送引擎前剥掉所有 CJK 字符与中文标点。
  - 停顿消除：合成在后台逐句进行，播当前句时下一句已经在算、并写入缓存。
    播放用同一条声流按顺序写出，句和句之间不再停下来等推理。
    开读前会先备好约十余秒音频（或全文，以先完成的为准），避免短句刚读完、
    长句还在算时出现空档。句子按 (文本,音色,语速) 缓存，重播不再重算。
  - 播放控制：播放 / 暂停 / 继续 / 停止 / 从第 N 句 / 单句。

部署化模型根目录解析优先级：
  1) 环境变量 KOKORO_MODEL_ROOT（部署时显式指定，最优先）
  2) 本模块同级 tts_model/（随项目打包 / 拷贝进去）
  3) 开发态：兄弟目录 English_Component/reading_engine/tts_model
"""
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import re
import threading
import time
from pathlib import Path

import numpy as np

try:
    import soundfile as sf
except Exception:
    sf = None

# c10.dll 只能在 PySide2 之前第一次加载。桌面入口 app/main.py 会提前 import torch。
# 界面起来之后再 import，Windows 会 WinError 1114，同一进程里重试也无效。
_TORCH_OK = "torch" in sys.modules
_TORCH_ERR = ""
if not _TORCH_OK:
    _TORCH_ERR = "torch 尚未在 PySide2 之前加载，c10.dll 不能在界面起来后再初始化。"

try:
    import sounddevice as sd
except Exception:
    sd = None

SAMPLE_RATE = 24000
# 开声前先攒够这么多秒的成品音频，后面的句子才能在播放时接着算完。
PLAYBACK_LEAD_SECONDS = 10.0


def _lead_ready(total_samples: int, produced: bool, lead_samples: int) -> bool:
    """缓冲里已经能连续开读：全文都好了，或者攒够了提前量。"""
    return total_samples > 0 and (produced or total_samples >= lead_samples)


class _PlaybackBuffer:
    """合成线程往里追加句子，播放线程按采样点顺序取走。"""

    def __init__(self) -> None:
        self._pieces: list[tuple[np.ndarray, int, int]] = []
        self._total = 0
        self._playhead = 0
        self._produced = False
        self._lock = threading.Lock()
        self._added = threading.Event()
        self._cursor = 0

    def append(self, audio: np.ndarray, text_index: int) -> None:
        audio = np.array(audio, dtype=np.float32, copy=True).reshape(-1)
        if audio.size == 0:
            return
        with self._lock:
            start = self._total
            self._pieces.append((audio, int(text_index), start))
            self._total += int(audio.size)
        self._added.set()

    def finish(self) -> None:
        with self._lock:
            self._produced = True
        self._added.set()

    def stats(self) -> tuple[int, bool]:
        with self._lock:
            return self._total, self._produced

    def wait_for_audio(self, timeout: float) -> None:
        self._added.wait(timeout)
        self._added.clear()

    def index_at_playhead(self) -> int | None:
        with self._lock:
            if not self._pieces or self._total <= 0:
                return None
            sample = min(max(self._playhead, 1) - 1, self._total - 1)
            idx = self._pieces[0][1]
            for _audio, text_index, start in self._pieces:
                if start <= sample:
                    idx = text_index
                else:
                    break
            return idx

    def fill(self, frames: int, span_pieces: bool = True) -> tuple[np.ndarray, int, bool]:
        """取出最多 frames 个采样。默认可以跨句；播放时每取一次停在句界上。"""
        with self._lock:
            frames = max(0, int(frames))
            out = np.zeros(frames, dtype=np.float32)
            need = frames
            dest = 0
            while need > 0 and self._cursor < len(self._pieces):
                audio, _text_index, start = self._pieces[self._cursor]
                end = start + len(audio)
                if self._playhead >= end:
                    self._cursor += 1
                    continue
                off = self._playhead - start
                take = min(need, len(audio) - off)
                out[dest:dest + take] = audio[off:off + take]
                self._playhead += take
                dest += take
                need -= take
                if self._playhead >= end:
                    self._cursor += 1
                if not span_pieces:
                    break
            done = self._produced and self._playhead >= self._total
            return out, dest, done


def _resolve_model_root() -> Path:
    """部署化模型根目录解析。

    优先级：
      1) 环境变量 KOKORO_MODEL_ROOT（部署时显式指定）
      2) 本模块同级的 tts_model/（已随项目打包 / 拷贝）
      3) 开发态：兄弟目录 English_Component/reading_engine/tts_model
    """
    env = os.environ.get("KOKORO_MODEL_ROOT")
    if env and os.path.isdir(env):
        return Path(env)

    here = Path(__file__).resolve().parent
    bundled = here / "tts_model"
    if (bundled / "kokoro-v1_0.pth").exists():
        return bundled

    cur = here
    for _ in range(6):
        cand = cur / "English_Component" / "reading_engine" / "tts_model"
        if cand.is_dir():
            return cand
        parent = cur.parent
        if parent == cur:
            break
        cur = parent

    return bundled  # 兜底（缺失时会由 is_available 给出提示）


_MODEL_ROOT = _resolve_model_root()
MODEL_ROOT = _MODEL_ROOT
CONFIG_PATH = _MODEL_ROOT / "config.json"
MODEL_WEIGHT = _MODEL_ROOT / "kokoro-v1_0.pth"
VOICE_ROOT = _MODEL_ROOT / "voices"
LANG_CODE = "a"  # a=美式英语

VOICES = {
    "美式·Heart（女）": "af_heart",
    "美式·Bella（女）": "af_bella",
    "美式·Nicole（女）": "af_nicole",
    "美式·Sarah（女）": "af_sarah",
    "美式·Sky（女）": "af_sky",
    "美式·Adam（男）": "am_adam",
    "美式·Michael（男）": "am_michael",
    "美式·Liam（男）": "am_liam",
    "英式·Emma（女）": "bf_emma",
    "英式·George（男）": "bm_george",
    "英式·Lewis（男）": "bm_lewis",
}
DEFAULT_VOICE = "af_heart"

# CJK 统一表意、扩展区、兼容表意、日文假名、韩文音节、中文标点等
_CJK_RE = re.compile(
    "[㐀-䶿一-鿿豈-﫿"
    "぀-ヿ"
    "가-힯"
    "　-〿"
    "︰-﹏＀-￠"
    "－、。，．；：？！…—·「」『』【】《》〈〉“”‘’]"
)


def strip_cjk(text: str) -> str:
    """剥掉中文/日韩字符与全角标点，避免英文 TTS 念出 'Chinese letter'。"""
    text = _CJK_RE.sub(" ", text or "")
    return re.sub(r"\s+", " ", text).strip()


class TTSError(Exception):
    pass


def ensure_torch() -> bool:
    """确认 torch 已在 PySide2 之前加载。界面起来后再 import 会在 c10.dll 上失败，这里不再重试。"""
    global _TORCH_OK, _TORCH_ERR
    if _TORCH_OK or "torch" in sys.modules:
        _TORCH_OK = True
        _TORCH_ERR = ""
        return True
    return False


def is_available() -> bool:
    if not ensure_torch():
        return False
    try:
        import kokoro  # noqa: F401
    except Exception:
        return False
    return CONFIG_PATH.exists() and MODEL_WEIGHT.exists() and VOICE_ROOT.exists()


def missing_hint() -> str:
    if not _TORCH_OK:
        return "PyTorch 没有在界面库之前加载，语音不可用。\n" + _TORCH_ERR
    try:
        import kokoro  # noqa: F401
    except Exception:
        return ("未安装 TTS 依赖。请执行：\n"
                "pip install torch torchaudio kokoro \"misaki[en]\" "
                "soundfile sounddevice")
    if not MODEL_WEIGHT.exists() or not CONFIG_PATH.exists():
        return f"模型文件缺失，请放置于：\n{MODEL_ROOT}"
    return ""


class KokoroTTS:
    _instance = None
    _instance_lock = threading.Lock()

    def __init__(self):
        self._pipeline = None
        self._model_lock = threading.Lock()
        self._ready = threading.Event()
        self._init_error = ""
        self._init_started = False

        # 播放控制
        self._play_thread: threading.Thread | None = None
        self._stop_event = threading.Event()     # 停止（清空进度）
        self._pause_event = threading.Event()    # 暂停（set=暂停中）
        self._state_lock = threading.Lock()
        self._is_playing = False                 # 有播放线程在活动
        self._is_paused = False
        self._resume_index = 0                   # 暂停/停止后从哪句继续

        # 段落/音频缓存：key=(idx,voice,speed) -> np.ndarray
        self._segments: list[str] = []
        self._audio_cache: dict = {}
        self._phrase_cache: dict = {}
        self._cache_lock = threading.Lock()
        self._play_token = 0
        self._out_stream = None
        self._stream_lock = threading.Lock()

        self._synth_thread: threading.Thread | None = None
        self._is_synthesizing = False

        self.current_voice = DEFAULT_VOICE
        self.speed = 1.0

    # ------------------------------------------------------------------
    @classmethod
    def instance(cls) -> "KokoroTTS":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    # ------------------------------------------------------------------
    # 模型加载
    # ------------------------------------------------------------------
    def ensure_loaded(self) -> None:
        if self._init_started:
            return
        self._init_started = True
        threading.Thread(target=self._load_model, daemon=True).start()

    def _load_model(self) -> None:
        try:
            import warnings

            import torch
            from kokoro import KModel, KPipeline
            assert CONFIG_PATH.exists() and MODEL_WEIGHT.exists() and VOICE_ROOT.exists()
            device = "cuda" if torch.cuda.is_available() else "cpu"
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"dropout option adds dropout",
                    category=UserWarning,
                )
                warnings.filterwarnings(
                    "ignore",
                    message=r"torch.nn.utils.weight_norm",
                    category=FutureWarning,
                )
                model = KModel(
                    repo_id="hexgrad/Kokoro-82M",
                    config=str(CONFIG_PATH),
                    model=str(MODEL_WEIGHT),
                ).to(device).eval()
            self._pipeline = KPipeline(lang_code=LANG_CODE, model=model,
                                       repo_id="hexgrad/Kokoro-82M")
            self._device = device
        except Exception as exc:
            self._init_error = f"{type(exc).__name__}: {exc}"
        finally:
            self._ready.set()

    def wait_ready(self, timeout=None) -> bool:
        return self._ready.wait(timeout) and self._pipeline is not None

    def is_ready(self) -> bool:
        return self._pipeline is not None

    @property
    def init_error(self) -> str:
        return self._init_error

    # ------------------------------------------------------------------
    def set_voice(self, voice_file: str) -> None:
        self.current_voice = voice_file

    def set_speed(self, speed: float) -> None:
        self.speed = max(0.5, min(2.0, float(speed)))

    def _voice_path(self) -> str:
        p = VOICE_ROOT / f"{self.current_voice}.pt"
        if not p.exists():
            p = VOICE_ROOT / f"{DEFAULT_VOICE}.pt"
        return str(p)

    # ------------------------------------------------------------------
    # 分句
    # ------------------------------------------------------------------
    # 常见英文缩写（点后不视作句末）
    _ABBREV = ("Mr.", "Mrs.", "Ms.", "Dr.", "St.", "vs.", "etc.", "e.g.",
               "i.e.", "Jr.", "Sr.", "Prof.", "No.", "U.S.", "U.K.")

    @staticmethod
    def split_sentences(text: str, max_len: int = 300) -> list[str]:
        """英文分句。先剥 CJK，再按句末标点切（保护缩写），超长句按从句/硬切。"""
        text = strip_cjk(text)
        if not text:
            return []
        # 保护缩写：把缩写里的 . 临时替换，避免误拆（Mr. -> Mr∯）
        for ab in KokoroTTS._ABBREV:
            text = text.replace(ab, ab.replace(".", "∯"))
        sentences = re.split(r"(?<=[.!?])\s+", text)
        segments: list[str] = []
        for s in sentences:
            s = s.strip().lstrip("：:;，, ").strip()
            if not s:
                continue
            while len(s) > max_len:
                cut = max(s.rfind(",", 0, max_len), s.rfind(";", 0, max_len),
                          s.rfind(":", 0, max_len))
                if cut < max_len // 3:
                    cut = max_len
                segments.append(s[:cut + 1].strip())
                s = s[cut + 1:].strip()
            if s:
                segments.append(s)
        # 还原缩写点
        return [x.replace("∯", ".") for x in segments if x.replace("∯", "").strip()]

    # ------------------------------------------------------------------
    # 内部：合成单段（带缓存）；一次性把该段所有 chunk 合成后拼接
    # ------------------------------------------------------------------
    def _synth_segment(self, index: int) -> np.ndarray | None:
        key = (index, self.current_voice, self.speed)
        with self._cache_lock:
            cached = self._audio_cache.get(key)
        if cached is not None:
            return cached
        if not (0 <= index < len(self._segments)):
            return None
        seg = self._segments[index]
        parts: list[np.ndarray] = []
        with self._model_lock:
            voice = self._voice_path()
            try:
                for result in self._pipeline(seg, voice=voice, speed=self.speed):
                    if self._stop_event.is_set():
                        return None
                    if result.audio is not None:
                        parts.append(result.audio.detach().cpu().numpy())
            except Exception:
                return None
        if not parts:
            return None
        audio = np.concatenate(parts).astype(np.float32)
        with self._cache_lock:
            self._audio_cache[key] = audio
        return audio

    def _phrase_key(self, text: str) -> tuple:
        return (text, self.current_voice, round(float(self.speed), 3))

    def _synth_phrase(self, text: str, alive) -> np.ndarray | None:
        """合成一句并按文本缓存。alive() 为假时立刻停，不把半句写进缓存。"""
        text = strip_cjk(text).strip()
        if not text or not self.is_ready():
            return None
        key = self._phrase_key(text)
        with self._cache_lock:
            hit = self._phrase_cache.get(key)
        if hit is not None:
            return hit
        parts: list[np.ndarray] = []
        with self._model_lock:
            if not alive():
                return None
            with self._cache_lock:
                hit = self._phrase_cache.get(key)
            if hit is not None:
                return hit
            voice = self._voice_path()
            try:
                for result in self._pipeline(text, voice=voice, speed=self.speed):
                    if not alive():
                        return None
                    if result.audio is not None:
                        parts.append(result.audio.detach().cpu().numpy())
            except Exception:
                return None
            if not parts:
                return None
            audio = np.concatenate(parts).astype(np.float32, copy=False)
            with self._cache_lock:
                self._phrase_cache[key] = audio
                while len(self._phrase_cache) > 96:
                    self._phrase_cache.pop(next(iter(self._phrase_cache)))
            return audio

    # ------------------------------------------------------------------
    # 准备播放列表
    # ------------------------------------------------------------------
    def prepare(self, text: str) -> int:
        """设置当前播放文本（分句 + 清缓存 + 复位进度）。返回句子数。"""
        self.stop()
        # 过滤无有效内容的句子（避免空句被逐句跳过、表现得像"瞬间播完"）
        segments = [s for s in self.split_sentences(text)
                    if re.search(r"[A-Za-z0-9]", s)]
        self._segments = segments
        with self._cache_lock:
            self._audio_cache.clear()
        self._resume_index = 0
        return len(self._segments)

    @property
    def segment_count(self) -> int:
        return len(self._segments)

    # ------------------------------------------------------------------
    # 播放控制
    # ------------------------------------------------------------------
    def play(self, start_index: int = 0, on_progress=None, on_state=None) -> bool:
        """从 start_index 句开始播放。已在播放则返回 False。"""
        if not self.is_ready() or not self._segments:
            return False
        with self._state_lock:
            if self._is_playing and not self._is_paused:
                return False
            if self._is_playing and self._is_paused:
                # 当前处于暂停：改为继续（忽略 start_index，由 resume 处理）
                return False
            self._is_playing = True
            self._is_paused = False
        with self._stream_lock:
            self._play_token += 1
            token = self._play_token
            self._stop_event.clear()
            self._pause_event.clear()
        self._resume_index = max(0, start_index)
        self._play_thread = threading.Thread(
            target=self._play_worker,
            args=(self._resume_index, on_progress, on_state, token),
            daemon=True)
        self._play_thread.start()
        if callable(on_state):
            on_state("playing")
        return True

    def _play_worker(self, start_index, on_progress, on_state, token) -> None:
        try:
            if sd is None:
                return
            idx = max(0, int(start_index))
            total = len(self._segments)
            while 0 <= idx < total and token == self._play_token and not self._stop_event.is_set():
                while (self._pause_event.is_set() and token == self._play_token
                       and not self._stop_event.is_set()):
                    self._pause_event.wait(0.1)
                if token != self._play_token or self._stop_event.is_set():
                    break
                texts = self._segments[idx:]

                def on_index(i, base=idx):
                    abs_i = base + int(i)
                    self._resume_index = abs_i
                    if callable(on_progress):
                        try:
                            on_progress(abs_i, total)
                        except Exception:
                            pass

                result = self.stream_texts(texts, on_index=on_index, token=token)
                if result == "paused" and token == self._play_token:
                    idx = min(max(self._resume_index, 0), total - 1)
                    continue
                break
        except Exception:
            pass
        finally:
            ended = False
            with self._state_lock:
                if token == self._play_token:
                    self._is_playing = False
                    self._is_paused = False
                    ended = True
            if ended and callable(on_state):
                try:
                    on_state("stopped")
                except Exception:
                    pass

    def stream_texts(self, texts, on_index=None, token=None) -> str:
        """后台逐句合成，同一条声流连续播出。

        返回 done / paused / cancelled / empty / error。
        token 必须是 stop() 或 play() 签发的代次，过期调用不会清掉更新的停止标志。
        """
        if sd is None or not self.is_ready():
            return "empty"
        items: list[tuple[int, str]] = []
        for text_i, raw in enumerate(texts or []):
            parts = [p for p in self.split_sentences(str(raw))
                     if re.search(r"[A-Za-z0-9]", p)]
            for sent in parts:
                items.append((text_i, sent))
        if not items:
            return "empty"
        with self._stream_lock:
            if token is None:
                token = self._play_token
            if token != self._play_token:
                return "cancelled"
            self._stop_event.clear()

        def alive() -> bool:
            return self._play_token == token and not self._stop_event.is_set()

        buf = _PlaybackBuffer()

        def produce() -> None:
            try:
                for text_i, sent in items:
                    if not alive():
                        return
                    audio = self._synth_phrase(sent, alive)
                    if audio is None or not alive():
                        continue
                    buf.append(audio, text_i)
            finally:
                buf.finish()

        threading.Thread(target=produce, daemon=True).start()
        lead = int(PLAYBACK_LEAD_SECONDS * SAMPLE_RATE)
        while alive() and not self._pause_event.is_set():
            total, produced = buf.stats()
            if produced or _lead_ready(total, produced, lead):
                break
            buf.wait_for_audio(0.05)
        if not alive():
            return "cancelled"
        if self._pause_event.is_set():
            return "paused"
        total, _produced = buf.stats()
        if total <= 0:
            return "empty"

        stream = sd.OutputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            latency="high",
        )
        with self._stream_lock:
            if not alive():
                keep = False
            else:
                self._out_stream = stream
                keep = True
        if not keep:
            try:
                stream.close()
            except Exception:
                pass
            return "cancelled"
        try:
            stream.start()
        except Exception:
            self._drop_stream(stream, drain=False)
            return "error"
        if not alive() or self._out_stream is not stream:
            self._drop_stream(stream, drain=False)
            return "cancelled"
        played = False
        last_idx = None
        drain = False
        try:
            while alive() and not self._pause_event.is_set():
                samples, n, done = buf.fill(int(SAMPLE_RATE * 0.2), span_pieces=False)
                if n <= 0:
                    if done:
                        break
                    buf.wait_for_audio(0.05)
                    continue
                chunk = np.ascontiguousarray(samples[:n], dtype=np.float32).reshape(-1, 1)
                stream.write(chunk)
                played = True
                idx = buf.index_at_playhead()
                if idx is not None and idx != last_idx:
                    last_idx = idx
                    if callable(on_index):
                        try:
                            on_index(idx)
                        except Exception:
                            pass
            if not alive():
                outcome = "cancelled"
            elif self._pause_event.is_set():
                outcome = "paused"
            else:
                drain = played
                outcome = "done" if played else "empty"
            return outcome
        except Exception:
            if self._pause_event.is_set() and token == self._play_token:
                return "paused"
            if not alive():
                return "cancelled"
            return "error"
        finally:
            self._drop_stream(stream, drain=drain)

    def _drop_stream(self, stream, drain: bool = False) -> None:
        # 正常读完用 stop 把设备里剩下的声音放完；打断时 abort 立刻停。
        try:
            if drain:
                stream.stop()
            else:
                stream.abort()
        except Exception:
            pass
        with self._stream_lock:
            if self._out_stream is stream:
                self._out_stream = None
        try:
            stream.close()
        except Exception:
            pass

    def _abort_playback(self) -> None:
        with self._stream_lock:
            stream = self._out_stream
            self._out_stream = None
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass

    def pause(self) -> None:
        """暂停（保留进度，可从当前句继续）。"""
        with self._state_lock:
            if not (self._is_playing and not self._is_paused):
                return
            self._is_paused = True
            self._pause_event.set()
        self._abort_playback()

    def resume(self, on_progress=None, on_state=None) -> bool:
        """从暂停处继续（重播当前句）。

        暂停时播放线程还在，只是停在暂停循环里。这里只解除暂停，
        不能再开一条播放线程，否则两路声音叠在一起。
        """
        with self._state_lock:
            was_paused = self._is_playing and self._is_paused
        if was_paused:
            self._pause_event.clear()
            self._is_paused = False
            if callable(on_state):
                try:
                    on_state("playing")
                except Exception:
                    pass
            return True
        if not self._segments:
            return False
        return self.play(self._resume_index, on_progress=on_progress,
                         on_state=on_state)

    def stop(self) -> int:
        """停止并清空进度（回到开头）。返回新的播放代次。"""
        with self._stream_lock:
            self._play_token += 1
            token = self._play_token
            self._stop_event.set()
            self._pause_event.clear()
        with self._state_lock:
            self._is_playing = False
            self._is_paused = False
        self._resume_index = 0
        self._abort_playback()
        return token

    @property
    def is_playing(self) -> bool:
        with self._state_lock:
            return self._is_playing and not self._is_paused

    @property
    def is_paused(self) -> bool:
        with self._state_lock:
            return self._is_paused

    @property
    def is_active(self) -> bool:
        """播放中或暂停中（有未完成的播放会话）"""
        with self._state_lock:
            return self._is_playing

    @property
    def resume_index(self) -> int:
        return self._resume_index

    # ------------------------------------------------------------------
    # 单句合成（供单句播放/翻译弹窗朗读）
    # ------------------------------------------------------------------
    def synth_text(self, text: str) -> np.ndarray | None:
        """合成任意短文本为 numpy（同步，调用方放子线程）。自动剥 CJK。"""
        return self._synth_phrase(text, lambda: True)

    @staticmethod
    def play_array(audio: np.ndarray) -> None:
        """同步播放一段 numpy 音频（调用方放子线程）。"""
        if sd is None or audio is None:
            return
        sd.play(audio, SAMPLE_RATE)
        sd.wait()

    # ------------------------------------------------------------------
    # 导出全文为 wav
    # ------------------------------------------------------------------
    def synthesize_to_file(self, text: str, out_path: str,
                           on_progress=None, on_done=None) -> bool:
        if not self.is_ready() or not text.strip():
            return False
        if self._is_synthesizing:
            return False
        self._is_synthesizing = True
        self._synth_thread = threading.Thread(
            target=self._synth_worker,
            args=(text, out_path, on_progress, on_done),
            daemon=True)
        self._synth_thread.start()
        return True

    def _synth_worker(self, text, out_path, on_progress, on_done) -> None:
        segments = self.split_sentences(text)
        total = len(segments)
        chunks: list[np.ndarray] = []
        ok, msg = True, ""
        try:
            for idx, seg in enumerate(segments):
                parts = []
                with self._model_lock:
                    for r in self._pipeline(seg, voice=self._voice_path(), speed=self.speed):
                        if r.audio is not None:
                            parts.append(r.audio.detach().cpu().numpy())
                if parts:
                    chunks.append(np.concatenate(parts))
                if callable(on_progress):
                    try:
                        on_progress(idx + 1, total)
                    except Exception:
                        pass
            if not chunks:
                raise RuntimeError("未生成任何音频片段")
            full = np.concatenate(chunks).astype(np.float32)
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            sf.write(out_path, full, SAMPLE_RATE)
        except Exception as exc:
            ok, msg = False, f"{type(exc).__name__}: {exc}"
        finally:
            self._is_synthesizing = False
            if callable(on_done):
                try:
                    on_done(ok, msg)
                except Exception:
                    pass

    @property
    def is_synthesizing(self) -> bool:
        return self._is_synthesizing

    # 兼容旧接口
    def start_read(self, text, on_progress=None, on_finished=None) -> bool:
        self.prepare(text)
        return self.play(0, on_progress=on_progress,
                         on_state=lambda s: on_finished() if s == "stopped" and callable(on_finished) else None)

    def stop_read(self) -> None:
        self.stop()

    def release(self) -> None:
        self.stop()
        if self._pipeline is not None:
            try:
                import torch
                if getattr(self, "_device", "cpu") == "cuda":
                    torch.cuda.empty_cache()
            except Exception:
                pass


__all__ = [
    "KokoroTTS",
    "strip_cjk",
    "VOICES",
    "is_available",
    "missing_hint",
    "MODEL_ROOT",
    "MODEL_WEIGHT",
    "CONFIG_PATH",
    "VOICE_ROOT",
    "SAMPLE_RATE",
]
