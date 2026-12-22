from __future__ import annotations

import threading

import numpy as np

from .asr import WhisperTranscriber
from .config import Settings
from .emotion.features import SAMPLE_RATE
from .emotion.predictor import create_predictor
from .feedback import FeedbackGenerator
from .schemas import AnalysisResponse, Emotion, ResultItem


class NoSpeechError(ValueError):
    pass


class InterviewAnalyzer:
    """전사 → 문장별 감정 추정 → 피드백 생성."""

    def __init__(self, transcriber, predictor, feedback):
        self.transcriber, self.predictor, self.feedback = transcriber, predictor, feedback
        self._lock = threading.Lock()  # CPU 추론은 한 번에 한 요청만

    @classmethod
    def from_settings(cls, s: Settings) -> "InterviewAnalyzer":
        predictor = create_predictor(s.emotion_backend, s.wavlm_head_weights, s.cnn_lstm_weights, s.wavlm_model or None)
        return cls(WhisperTranscriber(s), predictor, FeedbackGenerator(s))

    def analyze(self, audio: np.ndarray, question: str = "") -> AnalysisResponse:
        if audio.size < SAMPLE_RATE // 2 or float(np.abs(audio).max()) < 1e-3:
            raise NoSpeechError("녹음에서 음성을 찾지 못했습니다. 마이크를 확인하고 다시 녹음해 주세요.")
        with self._lock:
            sentences = self.transcriber.transcribe(audio, question)
            if not sentences:
                raise NoSpeechError("녹음에서 음성을 찾지 못했습니다. 마이크를 확인하고 다시 녹음해 주세요.")
            results = []
            for s in sentences:
                clip = audio[int(max(0.0, s.start - 0.1) * SAMPLE_RATE) : int((s.end + 0.1) * SAMPLE_RATE)]
                emotions = [Emotion(label=k, score=v) for k, v in self.predictor.predict(clip)]
                results.append(ResultItem(sentence=s.text, emotions=emotions, start=round(s.start, 2), end=round(s.end, 2)))
        feedback, source = self.feedback.generate(question, results)
        return AnalysisResponse(message="분석이 완료되었습니다!", results=results, feedback=feedback, feedback_source=source)
