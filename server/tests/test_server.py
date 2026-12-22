import io
import wave

import numpy as np
import pytest
import torch
from fastapi.testclient import TestClient

from interview_server.analyzer import InterviewAnalyzer
from interview_server.asr import Sentence, Word, group_sentences
from interview_server.config import Settings
from interview_server.emotion.features import SAMPLE_RATE, log_mel, trim_silence
from interview_server.emotion.labels import EMOTIONS, EMOTIONS_KO, parse_ravdess_name
from interview_server.emotion.model import CNNLSTM, WavLMHead
from interview_server.emotion.predictor import CnnLstmPredictor, create_predictor
from interview_server.feedback import FeedbackGenerator, build_user_prompt, rule_based_feedback
from interview_server.main import create_app
from interview_server.schemas import Emotion, ResultItem


def tone(seconds=2.0, amp=0.3):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * 220 * t) * (1 + np.sin(2 * np.pi * 3 * t))).astype(np.float32) / 2


def wav_bytes(y):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes((y * 32767).astype("<i2").tobytes())
    return buf.getvalue()


class FakeTranscriber:
    def __init__(self, sentences):
        self.sentences, self.question = sentences, None

    def transcribe(self, audio, question=""):
        self.question = question
        return self.sentences


@pytest.fixture
def weights(tmp_path):
    m = CNNLSTM()
    path = tmp_path / "w.pt"
    torch.save({"state_dict": m.state_dict(), "config": m.config, "labels": EMOTIONS, "info": {}}, path)
    return path


@pytest.fixture
def client(weights):
    tr = FakeTranscriber([Sentence("저는 팀 프로젝트에서 앱을 개발했습니다.", 0.0, 1.0), Sentence("감사합니다.", 1.1, 2.0)])
    settings = Settings(_env_file=None, openai_api_key="", max_upload_mb=1)
    analyzer = InterviewAnalyzer(tr, CnnLstmPredictor(weights), FeedbackGenerator(settings))
    with TestClient(create_app(settings, analyzer)) as c:
        c.transcriber = tr
        yield c


def test_analyze_contract(client):
    r = client.post("/analyze", files={"file": ("a.wav", wav_bytes(tone()), "audio/*")}, data={"question": "지원 동기는?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"message", "results", "feedback", "feedback_source"}
    assert body["feedback_source"] == "rule" and "총평:" in body["feedback"]
    assert len(body["results"]) == 2
    e = body["results"][0]["emotions"]
    assert {x["label"] for x in e} == set(EMOTIONS_KO.values())
    assert sum(x["score"] for x in e) == pytest.approx(1, abs=1e-2)
    assert [x["score"] for x in e] == sorted((x["score"] for x in e), reverse=True)
    assert client.transcriber.question == "지원 동기는?"


def test_question_is_optional_for_old_clients(client):
    assert client.post("/analyze", files={"file": ("a.wav", wav_bytes(tone()))}).status_code == 200


@pytest.mark.parametrize(
    "data,status",
    [(b"not audio at all", 400), (wav_bytes(np.zeros(SAMPLE_RATE * 2, np.float32)), 422), (b"0" * (1024 * 1024 + 1), 413)],
)
def test_bad_uploads(client, data, status):
    r = client.post("/analyze", files={"file": ("a.m4a", data)})
    assert r.status_code == status and r.json()["detail"]


def test_no_speech(client):
    client.transcriber.sentences = []
    assert client.post("/analyze", files={"file": ("a.wav", wav_bytes(tone()))}).status_code == 422


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_group_sentences():
    w = [Word(" 안녕하세요.", 0, 1), Word(" 저는", 1.1, 1.3), Word(" 개발자", 1.3, 1.8), Word(" 네", 3.5, 3.7)]
    assert [s.text for s in group_sentences(w)] == ["안녕하세요.", "저는 개발자", "네"]
    assert group_sentences([]) == []


def test_ravdess_name():
    assert parse_ravdess_name("03-01-06-01-02-01-12.wav") == (5, 1, 12)
    assert parse_ravdess_name("03-01-01-01-02-01-01.wav") == (0, 0, 1)


def test_model_uses_time_order_and_ignores_padding():
    """원본의 핵심 결함(시간 축 평균)에 대한 회귀 테스트."""
    torch.manual_seed(0)
    m = CNNLSTM().eval()
    x = torch.randn(1, 3, 64, 160)
    n = torch.tensor([160])
    with torch.no_grad():
        a = m(x, n)[0]
        assert not torch.allclose(a, m(x.flip(-1), n)[0], atol=1e-4)
        # 패딩은 CNN 수용 영역만큼의 경계 효과 외에는 결과를 바꾸지 않아야 한다
        padded = m(torch.nn.functional.pad(x, (0, 80)), n)[0]
        assert torch.allclose(a.softmax(1), padded.softmax(1), atol=0.05)


def test_features_volume_invariant_and_short_input():
    y = tone(1.0)
    assert np.allclose(log_mel(y), log_mel(y * 0.1), atol=1e-2)
    assert log_mel(np.zeros(10, np.float32)).shape[:2] == (3, 64)
    padded = np.concatenate([np.zeros(8000, np.float32), y, np.zeros(8000, np.float32)])
    assert trim_silence(padded).size < padded.size - 12000


def test_predictor_long_audio(weights):
    p = CnnLstmPredictor(weights).predict_proba(tone(11))
    assert p.shape == (8,) and p.sum() == pytest.approx(1, abs=1e-4)


def test_auto_backend_falls_back_to_cnn_lstm(weights, tmp_path):
    missing = tmp_path / "none.pt"
    assert create_predictor("auto", missing, weights).name == "cnn_lstm"
    with pytest.raises(FileNotFoundError):
        create_predictor("wavlm", missing, weights)
    with pytest.raises(ValueError):
        create_predictor("typo", missing, weights)


def test_wavlm_head_shapes():
    head = WavLMHead(layers=3, dim=16)
    head.set_normalizer(torch.randn(20, 3, 16))
    e, g = head.eval()(torch.randn(4, 3, 16))
    assert e.shape == (4, 8) and g.shape == (4, 2)


def item(text, label="차분함", score=0.8, dur=3.0):
    return ResultItem(sentence=text, emotions=[Emotion(label=label, score=score)], start=0, end=dur)


def test_rule_feedback_sections_and_findings():
    fb = rule_based_feedback("q", [item("음, 저는 어 앱을 개발했습니다."), item("가" * 80), item("떨렸습니다.", "불안", 0.9)])
    for title in ["총평:", "사용자가 면접관에게 전달하고자 한 바:", "어색한 문장과 피드백:", "칭찬할 만한 문장:", "강조하면 좋을 경험:"]:
        assert title in fb
    assert "80자로 긴 문장" in fb and "군더더기 표현이 2번" in fb and "'불안'" in fb


def test_rule_feedback_avoids_false_findings():
    fb = rule_based_feedback(
        "q",
        [item("저는 도움이 되는 서비스를 만드는 개발자가 되고 싶습니다."), item("음, 그 과정에서 느린 문제를 분석하고 절반으로 줄였습니다.")],
    )
    assert "군더더기 표현이 1번" in fb  # '그 과정'은 군더더기가 아니다
    praise = fb.split("칭찬할 만한 문장:")[1].split("강조하면")[0]
    assert "절반으로" in praise and "싶습니다" not in praise


def test_openai_failure_falls_back(monkeypatch):
    g = FeedbackGenerator(Settings(_env_file=None, openai_api_key=""))

    class Boom:
        @property
        def chat(self):
            raise RuntimeError("network")

    g._client = Boom()
    text, source = g.generate("q", [item("안녕하세요.")])
    assert source == "rule" and "총평:" in text


def test_prompt_contains_question_and_emotion():
    p = build_user_prompt("지원 동기는?", [item("안녕하세요.")])
    assert "지원 동기는?" in p and "차분함 0.80" in p
