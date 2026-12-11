"""
Ryan_AI — Kaggle GPU Worker for Qwen2.5-VL models (NVIDIA Tesla T4 x2)

Outbound-only WebSocket worker:
  Kaggle Notebook  --[WSS + X-Worker-Token]-->  Render Backend (/internal/worker/connect)

Never logs or exposes RYAN_WORKER_TOKEN.
"""

from __future__ import annotations

import asyncio
import base64
import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple


def _ensure_dependencies() -> None:
    """Install required runtime libraries inside Kaggle if missing."""
    needed = {
        "websockets": "websockets>=13.0",
        "qwen_vl_utils": "qwen-vl-utils>=0.0.10",
        "accelerate": "accelerate>=1.1.0",
    }
    missing = []
    for mod, pkg in needed.items():
        try:
            importlib.import_module(mod)
        except ImportError:
            missing.append(pkg)

    try:
        import transformers  # noqa: F401
        from transformers import Qwen2_5_VLForConditionalGeneration  # noqa: F401
    except Exception:
        missing.append("transformers>=4.57.0")

    if missing:
        print(f"[BOOT] Installing dependencies: {missing}")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "-U", *missing]
        )


_ensure_dependencies()

import requests
import torch
import websockets
from PIL import Image
from qwen_vl_utils import process_vision_info
from transformers import (
    AutoProcessor,
    Qwen2_5_VLForConditionalGeneration,
    StoppingCriteria,
    StoppingCriteriaList,
    TextIteratorStreamer,
)

MODEL_ID = os.getenv("MODEL_HF_ID", "Qwen/Qwen2.5-VL-3B-Instruct")
PUBLIC_MODEL_ALIAS = os.getenv("PUBLIC_MODEL_ALIAS", "qwen2.5-vl-3b")
MAX_MODEL_LEN = int(os.getenv("MAX_MODEL_LEN", "8192"))
DEFAULT_MAX_NEW_TOKENS = int(os.getenv("MAX_NEW_TOKENS", "2048"))
HEARTBEAT_INTERVAL = 15
SESSION_MAX_SECONDS = 11.5 * 3600


def _get_secret(name: str, default: str = "") -> str:
    val = os.getenv(name, "").strip()
    if val:
        return val
    try:
        from kaggle_secrets import UserSecretsClient  # type: ignore

        client = UserSecretsClient()
        secret = client.get_secret(name)
        if secret:
            return str(secret).strip()
    except Exception:
        pass
    return default


def inspect_hardware() -> Dict[str, Any]:
    """Run real GPU/CPU/disk diagnostics."""
    try:
        smi = subprocess.check_output(["nvidia-smi"], text=True, timeout=10)
        print("[GPU] nvidia-smi:\n" + smi)
    except Exception as exc:
        print(f"[GPU] nvidia-smi unavailable: {exc}")

    gpu_count = torch.cuda.device_count() if torch.cuda.is_available() else 0
    devices: List[Dict[str, Any]] = []
    for i in range(gpu_count):
        props = torch.cuda.get_device_properties(i)
        devices.append(
            {
                "index": i,
                "name": torch.cuda.get_device_name(i),
                "vram_gb": round(props.total_memory / (1024**3), 2),
                "compute_capability": f"{props.major}.{props.minor}",
            }
        )
    disk = shutil.disk_usage("/")
    info = {
        "count": gpu_count,
        "cuda_version": torch.version.cuda,
        "torch_version": torch.__version__,
        "devices": devices,
        "disk_free_gb": round(disk.free / (1024**3), 2),
    }
    print(f"[HW] {json.dumps(info, ensure_ascii=False)}")
    return info


class CancelStoppingCriteria(StoppingCriteria):
    def __init__(self, cancel_event: threading.Event) -> None:
        self.cancel_event = cancel_event

    def __call__(
        self, input_ids: torch.LongTensor, scores: torch.FloatTensor, **kwargs: Any
    ) -> bool:
        return self.cancel_event.is_set()


class Qwen25VLRuntime:
    def __init__(self) -> None:
        self.model: Optional[Qwen2_5_VLForConditionalGeneration] = None
        self.processor: Optional[AutoProcessor] = None
        self.quantization_mode = "fp16"
        self.inference_lock = threading.Lock()

    def load_once(self) -> None:
        if self.model is not None and self.processor is not None:
            return

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA GPU is not available in this Kaggle session.")

        gpu_count = torch.cuda.device_count()
        max_memory = {i: "13GiB" for i in range(gpu_count)}
        max_memory["cpu"] = "24GiB"

        print(f"[MODEL] Loading processor for {MODEL_ID}...")
        self.processor = AutoProcessor.from_pretrained(MODEL_ID)

        force_4bit = os.getenv("LOAD_IN_4BIT", "0").strip().lower() in {
            "1",
            "true",
            "yes",
        }

        if force_4bit:
            print(f"[MODEL] Loading {MODEL_ID} in forced 4-bit NF4...")
            from transformers import BitsAndBytesConfig

            bnb_cfg = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_quant_type="nf4",
            )
            self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
                MODEL_ID,
                quantization_config=bnb_cfg,
                device_map="auto",
                max_memory=max_memory,
                low_cpu_mem_usage=True,
            )
            self.quantization_mode = "4bit-nf4"
            self.model.eval()
            print(f"[MODEL] Loaded successfully ({self.quantization_mode}).")
            return

        # T4 (sm_75) requires FP16 (never force BF16 on T4)
        try:
            print(f"[MODEL] Loading {MODEL_ID} in float16 across {gpu_count} GPU(s)...")
            self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
                MODEL_ID,
                torch_dtype=torch.float16,
                device_map="auto",
                max_memory=max_memory,
                low_cpu_mem_usage=True,
            )
            self.quantization_mode = "fp16"
        except torch.cuda.OutOfMemoryError:
            print("[MODEL] FP16 OOM — falling back to 4-bit quantization...")
            torch.cuda.empty_cache()
            from transformers import BitsAndBytesConfig

            bnb_cfg = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_quant_type="nf4",
            )
            self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
                MODEL_ID,
                quantization_config=bnb_cfg,
                device_map="auto",
                max_memory=max_memory,
                low_cpu_mem_usage=True,
            )
            self.quantization_mode = "4bit-nf4"

        self.model.eval()
        print(f"[MODEL] Loaded successfully ({self.quantization_mode}).")

    def _decode_image(self, url: str) -> Image.Image:
        if url.startswith("data:"):
            _, b64_data = url.split(";base64,", 1)
            raw = base64.b64decode(b64_data)
            return Image.open(BytesIO(raw)).convert("RGB")
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        return Image.open(BytesIO(resp.content)).convert("RGB")

    def _to_qwen_messages(
        self, raw_messages: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], int]:
        converted: List[Dict[str, Any]] = []
        image_count = 0
        for msg in raw_messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if isinstance(content, str):
                converted.append(
                    {"role": role, "content": [{"type": "text", "text": content}]}
                )
            elif isinstance(content, list):
                parts: List[Dict[str, Any]] = []
                for p in content:
                    ptype = p.get("type")
                    if ptype == "text":
                        parts.append({"type": "text", "text": str(p.get("text") or "")})
                    elif ptype == "image_url":
                        image_count += 1
                        img_url = str((p.get("image_url") or {}).get("url") or "")
                        pil_img = self._decode_image(img_url)
                        parts.append({"type": "image", "image": pil_img})
                converted.append({"role": role, "content": parts})
        return converted, image_count

    def self_test(self) -> None:
        """Verify real text + vision processor + generation before going READY."""
        print("[SELFTEST] Running text + vision smoke test...")
        buf = BytesIO()
        Image.new("RGB", (64, 64), color=(30, 120, 200)).save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        test_msgs = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64}"},
                    },
                    {"type": "text", "text": "Reply with one word: READY."},
                ],
            }
        ]
        res = self.generate(
            messages=test_msgs,
            temperature=0.1,
            top_p=0.9,
            max_tokens=16,
            on_chunk=lambda _: None,
            cancel_event=threading.Event(),
        )
        print(f"[SELFTEST] OK -> {res['text']!r} ({res['output_tokens']} tokens)")

    def generate(
        self,
        messages: List[Dict[str, Any]],
        temperature: float,
        top_p: float,
        max_tokens: int,
        on_chunk: Any,
        cancel_event: threading.Event,
    ) -> Dict[str, Any]:
        assert self.model is not None and self.processor is not None
        t0 = time.monotonic()

        with self.inference_lock:
            qwen_messages, image_count = self._to_qwen_messages(messages)
            text_prompt = self.processor.apply_chat_template(
                qwen_messages, tokenize=False, add_generation_prompt=True
            )
            image_inputs, video_inputs = process_vision_info(qwen_messages)
            inputs = self.processor(
                text=[text_prompt],
                images=image_inputs,
                videos=video_inputs,
                padding=True,
                return_tensors="pt",
            )
            inputs = inputs.to(self.model.device)
            input_tokens = int(inputs["input_ids"].shape[-1])

            if input_tokens > MAX_MODEL_LEN:
                raise ValueError(
                    f"Input context ({input_tokens} tokens) exceeds MAX_MODEL_LEN ({MAX_MODEL_LEN})."
                )

            streamer = TextIteratorStreamer(
                self.processor.tokenizer,
                skip_prompt=True,
                skip_special_tokens=True,
            )
            stopping = StoppingCriteriaList([CancelStoppingCriteria(cancel_event)])

            do_sample = temperature > 0.0
            gen_kwargs: Dict[str, Any] = {
                **inputs,
                "max_new_tokens": min(max_tokens, DEFAULT_MAX_NEW_TOKENS),
                "streamer": streamer,
                "stopping_criteria": stopping,
                "do_sample": do_sample,
            }
            if do_sample:
                gen_kwargs["temperature"] = temperature
                gen_kwargs["top_p"] = top_p

            gen_error: List[BaseException] = []

            def _run() -> None:
                try:
                    with torch.inference_mode():
                        self.model.generate(**gen_kwargs)
                except BaseException as exc:
                    gen_error.append(exc)

            worker_thread = threading.Thread(target=_run, daemon=True)
            worker_thread.start()

            chunks: List[str] = []
            for delta in streamer:
                if cancel_event.is_set():
                    break
                if delta:
                    chunks.append(delta)
                    on_chunk(delta)

            worker_thread.join(timeout=10)
            if gen_error:
                raise gen_error[0]

            full_text = "".join(chunks)
            output_tokens = len(
                self.processor.tokenizer.encode(full_text, add_special_tokens=False)
            )
            latency_ms = int((time.monotonic() - t0) * 1000)

            note = (
                "Input tokens measured from Qwen2.5-VL processor (includes vision patch tokens)."
                if image_count > 0
                else None
            )

            del inputs
            torch.cuda.empty_cache()

            return {
                "text": full_text,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "image_count": image_count,
                "token_estimation_note": note,
                "latency_ms": latency_ms,
            }


def build_ws_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(base_url.rstrip("/"))
    scheme = "wss" if parsed.scheme == "https" else "ws"
    return f"{scheme}://{parsed.netloc}/internal/worker/connect"


async def run_worker() -> None:
    render_base = _get_secret(
        "RYAN_RENDER_BASE_URL", "https://ryan-ai-v6q3.onrender.com"
    )
    worker_token = _get_secret("RYAN_WORKER_TOKEN")
    worker_id = _get_secret("RYAN_WORKER_ID", "kaggle-t4x2-01")

    if not render_base or not worker_token:
        raise RuntimeError(
            "Missing RYAN_RENDER_BASE_URL or RYAN_WORKER_TOKEN in environment / Kaggle Secrets."
        )

    hw_info = inspect_hardware()
    runtime = Qwen25VLRuntime()
    started_at = time.monotonic()

    ws_url = build_ws_url(render_base)
    backoff = 2

    cancel_flags: Dict[str, threading.Event] = {}
    active_jobs = 0
    current_status = "LOADING"

    # Load model once before entering steady state
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, runtime.load_once)
    await loop.run_in_executor(None, runtime.self_test)
    current_status = "READY"

    while True:
        elapsed = time.monotonic() - started_at
        if elapsed >= SESSION_MAX_SECONDS:
            current_status = "QUOTA_EXHAUSTED"

        try:
            print(f"[WS] Connecting outbound to {ws_url} as {worker_id}...")
            async with websockets.connect(
                ws_url,
                additional_headers={"X-Worker-Token": worker_token},
                ping_interval=20,
                ping_timeout=20,
                max_size=20 * 1024 * 1024,
            ) as ws:
                backoff = 2
                await ws.send(
                    json.dumps(
                        {
                            "type": "hello",
                            # Keep the header authentication, but also include
                            # the token in the encrypted WSS hello payload as
                            # a fallback for proxies that strip custom headers.
                            "worker_token": worker_token,
                            "worker_id": worker_id,
                            "status": current_status,
                            "model": PUBLIC_MODEL_ALIAS,
                            "gpu_count": hw_info.get("count", 0),
                            "gpu_info": {
                                **hw_info,
                                "quantization": runtime.quantization_mode,
                            },
                            "runtime_version": f"transformers/{runtime.quantization_mode}",
                            "max_concurrent_jobs": 1,
                            "active_jobs": active_jobs,
                            "capabilities": {
                                "vision": True,
                                "streaming": True,
                                "max_context": MAX_MODEL_LEN,
                            },
                        }
                    )
                )

                async def heartbeat_loop() -> None:
                    while True:
                        await asyncio.sleep(HEARTBEAT_INTERVAL)
                        st = current_status
                        if time.monotonic() - started_at >= SESSION_MAX_SECONDS:
                            st = "QUOTA_EXHAUSTED"
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "heartbeat",
                                    "worker_id": worker_id,
                                    "status": st,
                                    "model": PUBLIC_MODEL_ALIAS,
                                    "gpu_count": hw_info.get("count", 0),
                                    "active_jobs": active_jobs,
                                    "uptime_seconds": int(time.monotonic() - started_at),
                                }
                            )
                        )

                hb_task = asyncio.create_task(heartbeat_loop())

                async def handle_job(job_msg: Dict[str, Any]) -> None:
                    nonlocal active_jobs, current_status
                    job_id = str(job_msg["job_id"])
                    cancel_ev = threading.Event()
                    cancel_flags[job_id] = cancel_ev
                    active_jobs += 1
                    current_status = "BUSY"
                    await ws.send(json.dumps({"type": "job_started", "job_id": job_id}))

                    async def _safe_send(payload: Dict[str, Any]) -> None:
                        try:
                            await ws.send(json.dumps(payload))
                        except Exception:
                            pass

                    def _send_chunk(delta: str) -> None:
                        asyncio.run_coroutine_threadsafe(
                            _safe_send(
                                {
                                    "type": "job_chunk",
                                    "job_id": job_id,
                                    "delta": delta,
                                }
                            ),
                            loop,
                        )

                    try:
                        result = await loop.run_in_executor(
                            None,
                            runtime.generate,
                            job_msg.get("messages", []),
                            float(job_msg.get("temperature", 0.7)),
                            float(job_msg.get("top_p", 0.8)),
                            int(job_msg.get("max_tokens", 2048)),
                            _send_chunk,
                            cancel_ev,
                        )
                        if cancel_ev.is_set():
                            await ws.send(
                                json.dumps({"type": "job_cancelled", "job_id": job_id})
                            )
                        else:
                            await ws.send(
                                json.dumps(
                                    {
                                        "type": "job_complete",
                                        "job_id": job_id,
                                        **result,
                                    }
                                )
                            )
                    except torch.cuda.OutOfMemoryError:
                        torch.cuda.empty_cache()
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "job_error",
                                    "job_id": job_id,
                                    "code": "gpu_oom",
                                    "message": "GPU hết VRAM khi xử lý yêu cầu. Hãy giảm độ dài ngữ cảnh hoặc kích thước ảnh.",
                                }
                            )
                        )
                    except Exception as exc:
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "job_error",
                                    "job_id": job_id,
                                    "code": "inference_error",
                                    "message": str(exc)[:300],
                                }
                            )
                        )
                    finally:
                        cancel_flags.pop(job_id, None)
                        active_jobs = max(0, active_jobs - 1)
                        current_status = "READY"

                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        mtype = msg.get("type")
                        if mtype == "welcome":
                            print(f"[WS] Registered successfully as {msg.get('worker_id', worker_id)}")
                        elif mtype == "error":
                            print(
                                f"[WS] Server rejected connection: "
                                f"code={msg.get('code')!r}, message={msg.get('message')!r}"
                            )
                        elif mtype == "execute_job":
                            asyncio.create_task(handle_job(msg))
                        elif mtype == "cancel_job":
                            ev = cancel_flags.get(str(msg.get("job_id") or ""))
                            if ev:
                                ev.set()
                finally:
                    hb_task.cancel()

        except websockets.exceptions.ConnectionClosed as exc:
            print(
                f"[WS] Disconnected (code={exc.code}, reason={exc.reason!r}). "
                f"Reconnecting in {backoff}s..."
            )
            await asyncio.sleep(backoff)
            backoff = min(60, backoff * 2)
        except Exception as exc:
            print(f"[WS] Disconnected ({type(exc).__name__}: {exc}). Reconnecting in {backoff}s...")
            await asyncio.sleep(backoff)
            backoff = min(60, backoff * 2)


if __name__ == "__main__":
    asyncio.run(run_worker())
