<p align="center"><img src="InterviewHelper_logo.png" width="120" alt="InterviewHelper 로고"></p>

# InterviewHelper

면접 답변을 녹음하면 문장별로 말투에 드러난 감정을 분석하고 피드백을 주는 Android 앱입니다.

2025년 1학기 해달 해커톤에서 팀 이모모모가 만든 프로젝트를 바탕으로, 남아 있지 않던 분석 서버와 모델 가중치를 다시 만들고 감정 인식 모델을 개선했습니다. **해커톤 당시의 팀 작업과 이후의 개인 작업은 [아래](#팀-작업과-개인-작업)에 나누어 적었습니다.**

| 홈 | 녹음 | 분석 중 | 분석 결과 | 피드백 |
| --- | --- | --- | --- | --- |
| ![홈](docs/images/home.png) | ![녹음](docs/images/recording.png) | ![분석 중](docs/images/loading.png) | ![분석 결과](docs/images/result.png) | ![피드백](docs/images/feedback.png) |

에뮬레이터에서 직접 실행한 화면입니다. 답변은 테스트용 합성 음성(TTS)입니다.

**[▶ 시연 영상 보기 (2분 6초)](docs/demo.mp4)**: 2025년 해커톤 당시 팀이 만든 버전입니다. 감정 분석과 피드백은 당시의 원본 모델과 서버가 만든 결과이며, 서버 코드 화면과 이메일 주소는 편집했습니다.

https://github.com/user-attachments/assets/10d44071-568d-44c2-9ab2-4bdc24c430d0

## 동작 과정

```mermaid
flowchart LR
    A[Android 앱<br>질문 선택 · 녹음] -->|POST /analyze| B[FastAPI 서버]
    B --> C[Whisper<br>전사 · 문장 구간]
    C --> D[감정 인식 모델<br>문장별 8감정]
    D --> E[피드백 생성]
    E --> F[결과 화면 · 기록 저장]
```

1. 홈에서 질문을 고르고 답변을 녹음합니다(최대 3분).
2. 서버가 음성을 한국어로 전사하고, 단어별 시간 정보로 문장 구간을 나눕니다.
3. 문장마다 해당 음성 구간의 감정을 추정합니다.
4. 말하기 속도, 군더더기 표현, 답변 구성(상황·과제·행동·결과)을 바탕으로 피드백을 만듭니다.
5. 결과는 계정별로 저장되어 홈의 "최근에 답변한 질문"에서 다시 볼 수 있습니다.

## 기술 스택

| 구분 | 사용 기술 |
| --- | --- |
| Android | Kotlin, Jetpack Compose, ViewModel, StateFlow, Hilt, Retrofit, MediaRecorder |
| 서버 | Python 3.11, FastAPI, faster-whisper(small, int8) |
| 감정 인식 | PyTorch, WavLM Base+, CNN-LSTM |
| 피드백 | 규칙 기반(기본), OpenAI API(선택) |
| 계정·기록 | 기기 내부 저장(기본), Firebase Authentication · Realtime Database(선택) |

## 감정 인식 모델

### 원본 모델의 문제

| 문제 | 영향 | 개선 |
| --- | --- | --- |
| CNN 출력에 `mean(-1)`을 적용해 시간 축을 평균 냄 | LSTM이 시간이 아니라 주파수 축을 읽음 | 시간 축을 유지하고, 패딩을 제외한 어텐션 풀링 사용 |
| 증강본을 합친 뒤 무작위로 학습·검증 분할 | 같은 녹음과 같은 배우가 양쪽에 들어가 점수가 부풀려짐 | 배우 단위 6-fold(학습 16명, 검증 4명, 시험 4명) |
| 감정 8개 × 성별 2개 = 16클래스 | 클래스당 데이터가 절반으로 줄어듦 | 감정 8개로 분류하고 성별은 학습 보조 과제로만 사용 |
| 앞 0.5초를 버리고 고정 길이로 자름 | 문장 길이가 제각각인 실제 답변과 맞지 않음 | 무음 제거와 가변 길이 입력 |
| 약한 백색 잡음 증강만 사용 | 마이크와 환경이 달라지면 취약 | 음높이, 속도, 음색, 잡음 증강 |

개선 CNN-LSTM과 별도로, 사전학습 음성 모델 WavLM Base+의 층별 특징에 작은 분류기를 학습했습니다. 이 모델이 서버의 기본 모델입니다.

### 결과

RAVDESS 음성 1,440개를 배우 24명 기준으로 나누어, **학습에 쓰지 않은 배우**로 평가했습니다. 세 모델 모두 같은 분할을 사용했습니다.

| 모델 | 정확도 (6-fold, 배우 24명) | UAR (6-fold) | 정확도 (fold 0·1, 배우 8명) |
| --- | --- | --- | --- |
| 원본 CNN-LSTM | 측정하지 않음 | 측정하지 않음 | 33.5% |
| 개선 CNN-LSTM | 49.2% ± 3.5%p | 47.9% | 52.9% |
| **WavLM + 분류기** (서버 기본) | **74.5% ± 5.3%p** | **74.8%** | **81.0%** |

- 8개 감정 중 하나를 맞히는 문제이므로 무작위 정확도는 12.5%입니다. UAR은 감정별 재현율의 평균이고, ±는 fold 간 표준편차입니다.
- 원본 모델은 CPU에서 fold 하나를 학습하는 데 1시간이 넘게 걸려 2개 fold만 평가했습니다. 원본과의 비교는 마지막 열과 아래 그림처럼 **같은 배우 8명**에서만 유효합니다. 예상 성능은 6-fold 값으로 봐야 합니다.
- 원본 노트북에 기록된 최고 검증 정확도 61.92%는 같은 배우와 같은 녹음의 증강본이 섞인 16클래스 점수라서 위 표와 직접 비교할 수 없습니다.

![모델 비교](docs/images/model_comparison.png)

WavLM 모델은 슬픔을 가장 어려워합니다. 슬픔의 51%만 맞혔고, 차분함(16%)이나 불안(14%)으로 자주 혼동했습니다.

![혼동 행렬](docs/images/confusion_matrix.png)

증강을 끄면 깨끗한 음성의 검증 점수(UAR)는 76~78%까지 올랐지만, 변형된 음성에서는 29~32%로 떨어졌습니다. 실제 녹음 환경을 고려해 두 점수의 평균이 높은 설정을 골랐습니다. 자세한 수치는 [ml/results](ml/results), 재현 방법은 [ml/README.md](ml/README.md)에 있습니다.

### 한계

- RAVDESS는 배우가 영어로 연기한 음성입니다. 위 점수는 **한국어 면접에서의 정확도가 아닙니다.** 한국어 면접 음성에 대한 정확도는 측정하지 못했습니다.
- WavLM 모델도 음높이, 속도, 잡음을 바꾼 음성에서는 정확도가 63.3%로 떨어집니다.
- 설정 선택에 쓴 검증 배우가 fold를 모두 합치면 24명 전체가 되므로, WavLM 점수는 조금 낙관적일 수 있습니다.
- 서버에 포함된 가중치는 24명 전체로 다시 학습한 것이라 그 자체의 시험 점수는 없습니다. 6-fold 점수가 예상 성능입니다.
- 결과는 말투에 대한 모델의 추정이며, 실제 심리 상태나 합격 가능성을 뜻하지 않습니다.

## 팀 작업과 개인 작업

### 해커톤 팀 작업 (2025)

앱의 기획, 화면 디자인과 이용 흐름, Android 앱, 원본 CNN-LSTM 학습 코드는 팀이 함께 만들었습니다. 원본 저장소는 [ysh020702/InterviewHelper](https://github.com/ysh020702/InterviewHelper)입니다.

| 이름 | 담당 |
| --- | --- |
| 양승환 | 팀장, Android 앱 및 서버 개발 총괄 |
| 이승호 | 음성 전처리 로직 구현, 감정 인식 모델 설계 및 개발 |
| 남상혁 | 기능명세서 작성, 감정 인식 모델 설계 및 개발 |
| 권태영 | UI/UX 디자인, 기능명세서 및 README 작성 |

이 저장소의 첫 커밋은 팀의 원본 소스입니다. 원본 저장소에서 병합되지 않았던 결과 화면 작업도 여기에 포함되어 있습니다. 이후 커밋이 개인 작업입니다. 원본 Colab 코드는 [ml/original](ml/original)에 그대로 두었습니다.

### 이후 개인 작업 (남상혁)

화면 디자인과 이용 흐름은 유지하고 내부를 다시 만들었습니다.

- **분석 서버**: 원본이 남아 있지 않아 앱의 통신 형식과 시연 영상을 기준으로 새로 작성했습니다.
- **감정 인식 모델**: 원본의 문제를 분석해 CNN-LSTM을 고치고, WavLM 기반 모델을 추가해 가중치를 새로 학습했습니다.
- **앱 데이터 계층**: Firebase 설정 없이도 가입, 기록 저장, 조회, 삭제가 되도록 기기 내부 저장소를 추가했습니다. 비밀번호는 PBKDF2로 해시해 저장합니다.
- **녹음과 통신**: 녹음 품질을 지정했고(44.1kHz, 96kbps), 실패하면 원인을 안내하고 같은 녹음으로 다시 시도할 수 있습니다. 분석이 끝난 녹음은 지웁니다.
- **보안**: 코드에 있던 서버 주소와 클라이언트 ID, 공용 데이터를 덮어쓰던 테스트 코드를 제거했습니다. 암호화되지 않은 HTTP 통신은 디버그 빌드에서만 허용합니다.
- **테스트**: 서버와 앱의 자동 테스트를 추가했습니다.

## 검증한 내용

| 대상 | 방법 | 결과 |
| --- | --- | --- |
| 서버 | 자동 테스트(pytest) | 18개 통과 |
| 앱 | 단위 테스트(JUnit) | 8개 통과 |
| 앱 | 에뮬레이터 테스트(가입 → 질문 선택 → 녹음 화면) | 1개 통과 |
| 앱과 서버 연동 | 에뮬레이터에서 업로드, 분석, 결과 저장, 기록 다시 보기와 삭제 | 정상 동작 |
| 오류 처리 | 서버가 꺼진 경우와 녹음이 무음인 경우 | 안내 후 재시도 가능 |
| 한국어 전사 | 합성 음성 4문장 | 원문과 일치 |
| 분석 시간 | 22.8초 답변 / 3분 답변 | 9~24초 / 72초 |
| 대체 모델 | 개선 CNN-LSTM으로 서버 실행 | 정상 응답 |

Android 15(API 35) 에뮬레이터와 노트북 CPU(Ryzen 7 7735HS)에서 측정했습니다. 분석 시간은 다른 작업이 함께 돌던 상태의 값이라 환경에 따라 달라집니다.

**검증하지 못한 부분**

- 실제 사람의 한국어 음성과 실제 기기 마이크. 에뮬레이터에서 녹음 파일이 정상적으로 만들어지는 것까지 확인했고, 말소리 분석은 그 파일을 TTS 음성으로 바꾸어 앱의 "다시 시도"로 확인했습니다.
- Firebase 모드와 Google 로그인, OpenAI 피드백의 실제 호출. 코드는 있지만 계정과 키로 실행해 보지 않았습니다.

## 실행 방법

### 1. 서버

Python 3.11이 필요합니다. 처음 실행할 때 Whisper small과 WavLM Base+ 모델을 자동으로 내려받습니다(합계 약 0.9GB).

```powershell
cd server
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn interview_server.main:app --host 127.0.0.1 --port 8000
```

`http://127.0.0.1:8000/health`에서 상태를 확인할 수 있습니다. 설정을 바꾸려면 `server/.env.example`을 `server/.env`로 복사해 수정합니다.

- `EMOTION_BACKEND=cnn_lstm`: 감정 인식에 WavLM 대신 개선 CNN-LSTM을 사용합니다.
- `OPENAI_API_KEY`: 값을 넣으면 피드백을 OpenAI API로 만듭니다. 이때 **답변 전사문이 OpenAI로 전송되고 요금이 발생합니다.** 비워 두면 외부로 보내지 않습니다.

### 2. Android 앱

Android Studio에서 저장소를 열고 에뮬레이터로 실행합니다. 기본 서버 주소는 에뮬레이터에서 개발 PC를 가리키는 `http://10.0.2.2:8000/`입니다.

실제 기기에서는 서버를 `--host 0.0.0.0`으로 실행하고, `local.properties`에 PC 주소를 적습니다. 서버에는 인증 기능이 없으므로 신뢰할 수 있는 네트워크에서만 사용하세요.

```properties
interviewhelper.serverUrl=http://192.168.0.10:8000/
```

Firebase를 쓰려면 본인 프로젝트의 `google-services.json`을 `app/`에 넣고 `local.properties`에 `interviewhelper.useFirebase=true`를 추가합니다. 이 파일은 저장소에 포함하지 않습니다.

### 3. 테스트

```powershell
cd server; .venv\Scripts\pip install -r requirements-dev.txt; .venv\Scripts\python -m pytest
```

```powershell
.\gradlew testDebugUnitTest connectedDebugAndroidTest
```

## 프로젝트 구조

```text
app/        Android 앱 (data · domain · presentation · di)
server/     FastAPI 분석 서버, 학습된 가중치(weights/), 테스트
ml/         학습·평가 코드, 원본 Colab 코드(original/), 측정 결과(results/)
docs/       README 이미지
```

## 라이선스와 데이터

- 팀 원본 저장소에 라이선스가 지정되어 있지 않아 이 저장소에도 별도의 라이선스를 부여하지 않았습니다. 원본 코드의 권리는 팀원 각자에게 있습니다.
- 감정 인식 가중치는 [RAVDESS](https://zenodo.org/records/1188976)(CC BY-NC-SA 4.0)로 학습했으므로 상업적으로 사용할 수 없습니다. 데이터셋은 저장소에 포함하지 않습니다.
- 사전학습 모델은 [WavLM Base+](https://huggingface.co/microsoft/wavlm-base-plus)와 [faster-whisper small](https://huggingface.co/Systran/faster-whisper-small)을 사용합니다.

> Livingstone SR, Russo FA (2018) The Ryerson Audio-Visual Database of Emotional Speech and Song (RAVDESS). PLoS ONE 13(5): e0196391.
