"""TrOCR line reader, shared by the handwriting service and the backend's local mode.

TrOCR reads ONE line of handwriting per image. Lines are found first (PaddleOCR's text
detection, or the YOLOv8 `handwriting_line` boxes) and cropped before they come here.

Model: TROCR_MODEL, default microsoft/trocr-base-handwritten (already trained on English
handwriting; works without fine-tuning). After fine-tuning in training/trocr_finetune.ipynb,
point TROCR_MODEL at your own model folder or Hugging Face repo.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

DEFAULT_MODEL = "microsoft/trocr-base-handwritten"
MAX_NEW_TOKENS = 64
BATCH = 8


@dataclass(frozen=True)
class LineRead:
    text: str
    score: float  # mean probability of the chosen tokens, 0..1


class TrocrReader:
    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        torch.set_num_threads(max(1, torch.get_num_threads()))
        self._torch = torch
        self.processor = TrOCRProcessor.from_pretrained(model_name)
        self.model = VisionEncoderDecoderModel.from_pretrained(model_name).eval()
        self.model_name = model_name
        self._lock = threading.Lock()

    def read_lines(self, images: list[np.ndarray]) -> list[LineRead]:
        """RGB line crops (H x W x 3, uint8) -> one LineRead per crop, same order."""
        results: list[LineRead] = []
        for start in range(0, len(images), BATCH):
            results.extend(self._read_batch(images[start : start + BATCH]))
        return results

    def _read_batch(self, images: list[np.ndarray]) -> list[LineRead]:
        from PIL import Image

        pil = [Image.fromarray(img).convert("RGB") for img in images]
        torch = self._torch
        with self._lock, torch.inference_mode():
            pixels = self.processor(images=pil, return_tensors="pt").pixel_values
            out = self.model.generate(
                pixels,
                max_new_tokens=MAX_NEW_TOKENS,
                num_beams=1,
                use_cache=True,  # the model's own config turns the cache off: ~40 % slower
                output_scores=True,
                return_dict_in_generate=True,
            )
        texts = self.processor.batch_decode(out.sequences, skip_special_tokens=True)
        scores = self._token_scores(out)
        return [LineRead(t.strip(), s) for t, s in zip(texts, scores, strict=True)]

    def _token_scores(self, out) -> list[float]:
        """Mean probability of each generated token (padding after the end is ignored)."""
        torch = self._torch
        probs = torch.stack([step.softmax(-1) for step in out.scores], dim=1)  # batch x steps x vocab
        chosen = out.sequences[:, 1 : 1 + probs.shape[1]]
        token_probs = probs.gather(-1, chosen.unsqueeze(-1)).squeeze(-1)
        pad = self.model.generation_config.pad_token_id
        mask = (chosen != pad).float() if pad is not None else torch.ones_like(token_probs)
        mean = (token_probs * mask).sum(1) / mask.sum(1).clamp(min=1)
        return [float(v) for v in mean]
