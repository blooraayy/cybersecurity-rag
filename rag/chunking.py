from __future__ import annotations

import math
import re


SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÜÑ¿¡0-9])")


def token_chunks(text: str, tokenizer, token_budget: int) -> list[str]:
    token_ids = tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"]
    if not token_ids:
        return [text.strip()] if text.strip() else []
    return [
        tokenizer.decode(token_ids[start:start + token_budget], skip_special_tokens=True).strip()
        for start in range(0, len(token_ids), token_budget)
    ]


def sentence_windows(text: str, window_sentences: int = 2, overlap_sentences: int = 1) -> list[str]:
    sentences = [part.strip() for part in SENTENCE_BOUNDARY.split(text.strip()) if part.strip()]
    if not sentences:
        return [text.strip()] if text.strip() else []
    step = max(1, window_sentences - overlap_sentences)
    windows = []
    for start in range(0, len(sentences), step):
        window = " ".join(sentences[start:start + window_sentences]).strip()
        if window:
            windows.append(window)
        if start + window_sentences >= len(sentences):
            break
    return windows or [text.strip()]


def split_document(text: str, tokenizer, token_budget: int, strategy: str) -> list[str]:
    if strategy == "tokens_256":
        return token_chunks(text, tokenizer, token_budget)
    if strategy == "sentence_windows_2_overlap_1":
        out = []
        for window in sentence_windows(text, window_sentences=2, overlap_sentences=1):
            ids = tokenizer(window, add_special_tokens=False, verbose=False)["input_ids"]
            out.extend([window] if len(ids) <= token_budget else token_chunks(window, tokenizer, token_budget))
        return out
    raise ValueError(f"Unknown chunk strategy: {strategy}")
