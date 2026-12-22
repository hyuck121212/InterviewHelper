from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """환경변수 또는 server/.env 로 설정한다."""

    model_config = SettingsConfigDict(env_file=SERVER_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    emotion_backend: str = "auto"  # wavlm | cnn_lstm | auto
    wavlm_model: str = ""  # 비우면 가중치에 기록된 인코더(microsoft/wavlm-base-plus)를 쓴다. 로컬 폴더도 가능
    wavlm_head_weights: Path = SERVER_DIR / "weights" / "emotion_wavlm_head.pt"
    cnn_lstm_weights: Path = SERVER_DIR / "weights" / "emotion_cnn_lstm.pt"

    whisper_model: str = "small"  # 모델 이름 또는 내려받은 폴더 경로
    whisper_language: str = "ko"
    whisper_compute_type: str = "int8"
    whisper_device: str = "cpu"

    # 키가 없으면 외부로 아무것도 보내지 않고 규칙 기반 피드백을 쓴다
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_timeout: float = 60.0

    max_upload_mb: int = 25
    max_audio_seconds: int = 200  # 앱의 최대 녹음 시간 180초 + 여유
