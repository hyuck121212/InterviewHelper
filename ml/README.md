# 감정 인식 모델 학습

모든 명령은 저장소 최상위에서 실행합니다. 데이터셋과 중간 결과(`ml/data/`, `ml/runs/`)는 커밋하지 않습니다.

## 1. 준비

```powershell
python -m venv .venv
.venv\Scripts\pip install -r server\requirements-dev.txt
```

[RAVDESS (Zenodo 1188976)](https://zenodo.org/records/1188976)에서 `Audio_Speech_Actors_01-24.zip`을 받아 `ml/data/ravdess/`에 풉니다. 1,440개 파일이며 라이선스는 CC BY-NC-SA 4.0(비상업)입니다.

## 2. 학습 순서

```powershell
# WavLM 임베딩 + 분류기 (서버 기본 모델)
python ml/prepare_embeddings.py --data ml/data/ravdess --variant 0
python ml/prepare_embeddings.py --data ml/data/ravdess --variant 1
python ml/prepare_embeddings.py --data ml/data/ravdess --variant 2
python ml/train_wavlm.py cv
python ml/train_wavlm.py final

# 개선 CNN-LSTM (추가 다운로드가 없는 대안)
python ml/prepare_data.py --data ml/data/ravdess
python ml/train.py cv
python ml/train.py final

# 원본 Colab 모델 재평가
python ml/baseline.py --data ml/data/ravdess --split actor --folds 0 1
```

결과를 모두 만든 뒤 `python ml/plot_results.py`를 실행하면 README의 그림이 `docs/images/`에 저장됩니다.

## 3. 평가 방법

- 배우 24명을 남녀 2명씩 6개 그룹으로 나눈 6-fold입니다. 각 fold는 학습 16명, 검증 4명, 시험 4명이며 서로 겹치지 않습니다.
- 원본 모델은 학습이 오래 걸려 fold 0과 1만 평가했습니다.
- epoch과 설정은 검증 배우 점수로만 정하고, 시험 배우 점수는 보고에만 씁니다.
- 증강본은 학습 배우에게만 사용합니다.
- 배포 가중치는 24명 전체로 다시 학습합니다. 따라서 이 가중치 자체의 시험 점수는 없으며, 6-fold 점수가 예상 성능입니다.

## 파일

| 파일 | 역할 |
| --- | --- |
| `original/` | 팀이 작성한 원본 Colab 코드 (수정하지 않음) |
| `baseline.py` | 원본 모델을 배우 단위 분할로 재평가 |
| `prepare_data.py`, `train.py` | 개선 CNN-LSTM |
| `prepare_embeddings.py`, `train_wavlm.py`, `sweep_wavlm.py` | WavLM 분류기 |
| `plot_results.py` | README 그림 생성 |
| `results/` | 실제 실행에서 나온 지표(JSON) |
