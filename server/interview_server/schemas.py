from pydantic import BaseModel, Field


class Emotion(BaseModel):
    label: str = Field(examples=["차분함"])
    score: float = Field(ge=0, le=1)


class ResultItem(BaseModel):
    sentence: str
    emotions: list[Emotion]
    start: float = Field(description="문장 시작 시각(초)")
    end: float = Field(description="문장 끝 시각(초)")


class AnalysisResponse(BaseModel):
    """Android 앱의 AnalysisResponse 와 짝을 이룬다. 기존 필드 이름은 유지한다."""

    message: str
    results: list[ResultItem]
    feedback: str
    feedback_source: str = Field(description="'openai' 또는 'rule'")
