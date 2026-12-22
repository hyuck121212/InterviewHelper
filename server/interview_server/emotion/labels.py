"""RAVDESS 감정 라벨 정의. 학습과 서버가 같은 순서를 공유한다."""

# RAVDESS 파일명 세 번째 필드(01~08) 순서
EMOTIONS = ["neutral", "calm", "happy", "sad", "angry", "fearful", "disgust", "surprised"]

EMOTIONS_KO = {
    "neutral": "중립",
    "calm": "차분함",
    "happy": "기쁨",
    "sad": "슬픔",
    "angry": "분노",
    "fearful": "불안",
    "disgust": "불쾌",
    "surprised": "놀람",
}

GENDERS = ["male", "female"]


def parse_ravdess_name(name: str) -> tuple[int, int, int]:
    """'03-01-06-01-02-01-12.wav' -> (감정 index, 성별 index, 배우 번호)."""
    parts = name.rsplit(".", 1)[0].split("-")
    if len(parts) != 7:
        raise ValueError(f"RAVDESS 파일명이 아닙니다: {name}")
    actor = int(parts[6])
    return int(parts[2]) - 1, (0 if actor % 2 else 1), actor
