"""InterviewHelper 음성 분석 서버.

    uvicorn interview_server.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import io
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile

from .analyzer import InterviewAnalyzer, NoSpeechError
from .audio import AudioDecodeError, decode_audio
from .config import Settings
from .schemas import AnalysisResponse

log = logging.getLogger("uvicorn.error")


def create_app(settings: Settings | None = None, analyzer: InterviewAnalyzer | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.analyzer = analyzer or InterviewAnalyzer.from_settings(settings)
        yield

    app = FastAPI(title="InterviewHelper API", version="1.0.0", lifespan=lifespan)

    @app.get("/health")
    def health(request: Request) -> dict:
        a = request.app.state.analyzer
        return {"status": "ok", "feedback": a.feedback.source, "emotion_model": a.predictor.name}

    @app.post("/analyze", response_model=AnalysisResponse)
    def analyze(request: Request, file: UploadFile = File(...), question: str = Form("")) -> AnalysisResponse:
        limit = settings.max_upload_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"파일은 {settings.max_upload_mb}MB 이하여야 합니다.")
        started = time.perf_counter()
        try:
            audio = decode_audio(io.BytesIO(data), settings.max_audio_seconds)  # 녹음은 디스크에 남기지 않는다
            result = request.app.state.analyzer.analyze(audio, question.strip()[:300])
        except AudioDecodeError as e:
            raise HTTPException(400, str(e)) from e
        except NoSpeechError as e:
            raise HTTPException(422, str(e)) from e
        log.info("analyze: %.1fs audio, %d sentences, %.1fs", audio.size / 16000, len(result.results), time.perf_counter() - started)
        return result

    return app


app = create_app()
