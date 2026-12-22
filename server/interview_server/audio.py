from __future__ import annotations

from typing import BinaryIO

import av
import numpy as np

from .emotion.features import SAMPLE_RATE


class AudioDecodeError(ValueError):
    pass


def decode_audio(source: str | BinaryIO, max_seconds: float | None = None) -> np.ndarray:
    """m4a/wav/mp3 등을 16 kHz 모노 float32 파형으로 바꾼다. (별도 ffmpeg 설치 불필요)"""
    chunks: list[np.ndarray] = []
    total = 0
    try:
        with av.open(source, mode="r", metadata_errors="ignore") as container:
            if not container.streams.audio:
                raise AudioDecodeError("오디오 트랙이 없습니다.")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    chunks.append(out.to_ndarray().reshape(-1))
                    total += chunks[-1].size
                if max_seconds and total > max_seconds * SAMPLE_RATE:
                    raise AudioDecodeError(f"녹음은 최대 {int(max_seconds)}초까지 분석할 수 있습니다.")
            for out in resampler.resample(None):
                chunks.append(out.to_ndarray().reshape(-1))
    except av.FFmpegError as e:
        raise AudioDecodeError("지원하지 않거나 손상된 오디오 파일입니다.") from e
    if not chunks:
        raise AudioDecodeError("오디오 데이터가 비어 있습니다.")
    return np.concatenate(chunks).astype(np.float32) / 32768.0
