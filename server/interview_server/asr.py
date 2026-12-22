"""Whisper 전사와 문장 단위 타임스탬프."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from .config import Settings

SENTENCE_END = (".", "?", "!", "。", "…")
PAUSE_SECONDS = 1.0


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Sentence:
    text: str
    start: float
    end: float


def group_sentences(words: Iterable[Word]) -> list[Sentence]:
    """단어 타임스탬프를 문장 부호 또는 1초 이상의 침묵 기준으로 묶는다."""
    sentences: list[Sentence] = []
    current: list[Word] = []

    def flush() -> None:
        text = "".join(w.text for w in current).strip()
        if text:
            sentences.append(Sentence(text, current[0].start, current[-1].end))
        current.clear()

    for w in words:
        if current and w.start - current[-1].end >= PAUSE_SECONDS:
            flush()
        current.append(w)
        if w.text.rstrip().endswith(SENTENCE_END):
            flush()
    if current:
        flush()
    return sentences


class WhisperTranscriber:
    def __init__(self, settings: Settings):
        from faster_whisper import WhisperModel

        self._language = settings.whisper_language or None
        self._model = WhisperModel(
            settings.whisper_model, device=settings.whisper_device, compute_type=settings.whisper_compute_type
        )

    def transcribe(self, audio: np.ndarray, question: str = "") -> list[Sentence]:
        segments, _ = self._model.transcribe(
            audio,
            language=self._language,
            word_timestamps=True,
            vad_filter=True,
            condition_on_previous_text=False,
            # 질문을 문맥으로 주면 관련 단어와 문장 부호가 더 안정적으로 나온다
            initial_prompt=f"면접 질문: {question} 답변입니다." if question else "면접 답변입니다.",
        )
        words = [Word(w.word, w.start, w.end) for s in segments for w in (s.words or [])]
        return group_sentences(words)
