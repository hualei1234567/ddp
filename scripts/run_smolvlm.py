"""在固定开源权重上运行一次真实 SmolVLM 帧级事件图推理。"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import av
import torch
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor

from ddp_data.lerobot.event_graph_adapter import convert_event_graph_to_suggestions

MODEL_ID = "HuggingFaceTB/SmolVLM-500M-Instruct"
MODEL_REVISION = "753c1752602b5e739af7a7fa6947a635051897a3"
PROMPT_VERSION = "ddp-smolvlm-frame-json-v1"


def _first_frame(video_path: Path) -> Image.Image:
    with av.open(str(video_path)) as container:
        frame = next(container.decode(video=0))
    return frame.to_image().convert("RGB")


def _parse_json(text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    candidates: list[dict[str, Any]] = []
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            candidates.append(value)
    if not candidates:
        raise ValueError("VLM 输出不含 JSON 对象")
    value = next(
        (candidate for candidate in reversed(candidates) if "events" in candidate),
        candidates[-1],
    )
    value.setdefault("events", [])
    value.setdefault("outcome", "UNKNOWN")
    return value


def run(video_path: Path, episode_id: str, model_dir: Path, fps: float) -> dict[str, Any]:
    processor = AutoProcessor.from_pretrained(model_dir)
    model = AutoModelForImageTextToText.from_pretrained(
        model_dir,
        torch_dtype=torch.float32,
        low_cpu_mem_usage=True,
    )
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model.to(device)

    prompt = (
        "Output exactly one valid JSON object and nothing else. If no clear action is visible, "
        'output {"events":[],"outcome":"UNKNOWN"}. Otherwise use '
        '{"events":[{"label":"move","start_frame":0,"end_frame":0,"confidence":0.5}],'
        '"outcome":"UNKNOWN"}. Confidence must be between 0 and 1.'
    )
    conversation = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": _first_frame(video_path)},
                {"type": "text", "text": prompt},
            ],
        }
    ]
    inputs = processor.apply_chat_template(
        conversation,
        add_generation_prompt=True,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
    )
    for key, value in list(inputs.items()):
        if torch.is_tensor(value):
            inputs[key] = value.to(device)
    with torch.inference_mode():
        generated = model.generate(**inputs, max_new_tokens=120, do_sample=False)
    raw_output = processor.batch_decode(generated, skip_special_tokens=True)[0]
    parsed = _parse_json(raw_output)
    events = []
    for item in parsed.get("events", []):
        if not isinstance(item, dict):
            continue
        events.append(
            {
                "label": str(item.get("label", "move")),
                "span": {
                    "start_frame": int(item.get("start_frame", 0)),
                    "end_frame": int(item.get("end_frame", 0)),
                },
                "confidence": float(item.get("confidence", 0.5)),
                "review_state": "auto",
            }
        )
    graph = {
        "schema": "embodied_event_graph_v1",
        "episode_id": episode_id,
        "fps": fps,
        "frame_count": 1,
        "events": events,
        "outcomes": [],
        "segments": [],
        "language": [],
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "prompt_version": PROMPT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "raw_output": raw_output,
    }
    graph["suggestions"] = convert_event_graph_to_suggestions(
        graph,
        model_id=MODEL_ID,
        model_version=MODEL_REVISION,
        prompt_version=PROMPT_VERSION,
        generated_at=graph["generated_at"],
    )
    return graph


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.video, args.episode_id, args.model_dir, args.fps)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"model": MODEL_ID, "revision": MODEL_REVISION, "suggestions": len(result["suggestions"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
