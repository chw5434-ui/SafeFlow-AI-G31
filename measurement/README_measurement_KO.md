# SafeFlow G31 측정 키트 (담당: 이종혁)

루브릭 **C5(15점)**와 보고서 **6장 Live performance**, 부록(실패 로그, 루프 로그 샘플)을 채우기 위한 도구입니다.

## 원칙
- **시스템 코드는 수정하지 않습니다.** `loop_logger.py`는 대시보드가 쓰는 API(`/api/start`, `/api/step`)를 똑같이 0.1초마다 호출하면서 기록만 합니다. 발표 이후 새 기능 금지 조건에 걸리지 않습니다.
- **발표에서 시연한 구성 그대로 측정합니다:** 노트북 추론 + Arduino Uno LED (USB 시리얼). 본 측정은 이 레포(v1.0-final = 발표 버전 V2 + 버그 수정 F01)로 합니다. 보고서에 측정 장비(노트북 모델, OS, Python 버전)를 적으세요.
- `--fast` 옵션은 스크립트 점검용입니다. **보고서 근거로 쓰면 안 됩니다.**
- 대시보드 탭과 측정 스크립트를 동시에 실행하지 마세요. 서버는 실험을 한 번에 하나만 돌립니다.
- 서버를 끄거나 다시 켜기 전에 측정 스크립트를 먼저 Ctrl+C로 멈추세요. 서버가 꺼져도 스크립트는 계속 요청을 보내며, 서버를 다시 켜면 그 스크립트가 신호를 계속 움직입니다 (실패 로그 F17).

## 파일
| 파일 | 용도 |
|---|---|
| `loop_logger.py` | 30회 시험(`trials`)과 60분 무인 운영(`soak`) 실행, 사이클별 로그 저장 |
| `analyze_loop_log.py` | 지연시간·오류·가동률·결과 요약, 부록용 샘플과 열 정의, 그래프 생성 |
| `failure_case_log_draft.csv` | 실패 로그 초안 15건. `[측정 후 기입]` 칸을 채우세요 |
| `failsafe_test_template.csv` | fail-safe 테스트 기록표 |
| `led_video_latency_template.csv` | (선택) 슬로모션 영상 교차 확인 기록표 |

## 0. 준비 (10분)
- 노트북 충전기 연결, **절전·화면 꺼짐 해제**(60분 운영 중 잠들면 실패로 기록됩니다), 백그라운드 업데이트 끄기
- Arduino IDE 시리얼 모니터 닫기
- 배선 사진을 찍어 두기 (3장 하드웨어 근거)
- 배선 테스트: `.venv\Scripts\python.exe -m g31sim.hardware --port COM3 --test`  
  G→Y→R→W→R→G 순서 후 약 2초 뒤 차량 빨강 점멸이면 정상

## 1. 서버 실행 (창 1)
```
cd SafeFlow_G31
.venv\Scripts\python.exe run.py --arduino COM3 --no-browser > measurement\server_console.txt 2>&1
```
COM3는 실제 포트로 바꾸세요. macOS/Linux는 `.venv/bin/python`, 포트는 `/dev/ttyACM0` 또는 `/dev/cu.usbmodem…`.  
콘솔 출력이 파일로 저장되므로 창에는 아무것도 안 보이는 게 정상입니다. `server_console.txt`의 `[Arduino] REJECT ...` 줄은 펌웨어가 거부한 전환 기록이니 마지막에 확인하세요.

## 2. 30회 시험 (창 2, 약 20~30분)
```
.venv\Scripts\python.exe measurement\loop_logger.py trials --n 30 --note "laptop <모델명> + Arduino Uno, COM3"
```
- 일반 보행 50%, 발표 4쪽 3단계 상황(정지·저속·장시간 정지·역방향·다중 보행자) 50%를 Low/High 교통량과 4개 보행자 유형에 돌아가며 배정합니다. seed가 고정되어 재현할 수 있습니다.
- 화면에 `SIGNAL -> W` 같은 줄이 신호가 바뀔 때마다 찍힙니다. **이 화면과 LED를 함께 휴대폰으로 찍어 두면** C5와 C7 증거로 쓸 수 있습니다.
- 결과: `measurement/runs/<날짜_시각>_trials/` 안에 `loop_log.csv`(사이클별), `trials.csv`(시험별), `run_meta.json`

## 3. 60분 무인 운영 (약 65분)
```
.venv\Scripts\python.exe measurement\loop_logger.py soak --minutes 65 --note "unattended, laptop + Arduino"
```
- 여유를 두고 65분으로 돌립니다. **시작할 때와 끝날 때 LED와 노트북 시계가 함께 보이는 사진**을 찍으세요. 그 사이에는 아무것도 만지지 않습니다.
- 중간에 멈추면 Ctrl+C. 그때까지의 기록은 저장됩니다.

## 4. fail-safe 테스트 (15분, 영상 필수)
`failsafe_test_template.csv`의 5가지 경우를 휴대폰으로 찍고, 영상 시간으로 "끊긴 순간 → 점멸 시작"을 기록합니다. 기대값은 약 2초입니다.
- 1·2번: `loop_logger.py trials --n 3`을 돌리다 보행 녹색(W) 또는 차량 녹색(G)일 때 Ctrl+C
- 3번: 서버 창에서 Ctrl+C
- 5번: **USB만으로 전원을 받는 Uno는 케이블을 뽑으면 보드도 꺼집니다.** 점멸이 아니라 소등이 나오면 그대로 기록하고, 실패 로그 F14를 채우세요. README의 "케이블을 뽑으면 fail-safe" 설명을 고칠 근거가 됩니다.
- 매번 다음 시험이 정상으로 시작되는지(R로 fail-safe 해제)도 확인합니다.

## 4-1. F01 재테스트: 수정 전/후 비교 (10분, 영상 필수)
C5의 "측정 → 조정" 근거입니다. 같은 절차를 두 버전에서 한 번씩 합니다.
1. **수정 전:** 발표 때 쓴 `SafeFlow_G31_V2_MultiPedestrian` 폴더에서 서버를 켜고(`run.py --arduino COM3 --no-browser`), **10초 기다린 뒤** `loop_logger.py trials --n 1`을 실행합니다. 첫 실험의 차량 녹색·황색이 LED에 보이는지 찍습니다. (예상: 점멸이 계속되고 G/Y가 안 보임)
2. **수정 후:** 이 레포(v1.0-final)로 같은 절차를 반복합니다. (예상: 정상 표시)
3. 결과를 `failure_case_log_draft.csv`의 F01 재테스트 칸에 적습니다. 예상과 다르면 다른 그대로 적으세요.

## 5. (선택) 슬로모션 교차 확인
240fps 슬로모션으로 터미널의 `SIGNAL -> X` 줄과 LED를 한 화면에 찍고, 프레임 번호를 `led_video_latency.csv`(템플릿 복사)에 적어 run 폴더에 넣으세요. 서버는 LED 명령을 보낸 **뒤에** 응답하고, 터미널 줄은 그 응답 뒤에 찍힙니다. 그래서 LED가 터미널보다 같거나 먼저 바뀌는 것이 정상이며, 이것으로 "로그상 결정 시각과 실제 점등 사이에 추가 지연이 없다"는 것을 보여줄 수 있습니다.

## 6. 분석
```
.venv\Scripts\python.exe measurement\analyze_loop_log.py measurement\runs\<30회 폴더> measurement\runs\<60분 폴더>
```
두 폴더를 각각 따로 분석한 결과도 보고서에 필요합니다(30회 시험 결과, 60분 운영 결과). 생성 파일:
- `summary.md` / `summary.json`: 6장 표에 들어갈 숫자
- `fig_latency.png`, `fig_timeline.png`: 6장 그래프
- `loop_log_sample.csv` + `loop_log_columns.md`: 부록 루프 로그 20~30행과 열 정의

## 7. 보고서에 쓰는 법 (지우에게 전달)
- **지연시간 정의:** "제어 사이클 지연 = 대시보드와 같은 API 요청부터 특성 갱신, RF 추론, 결정, Arduino로 시리얼 명령 전송, 응답까지의 시간. LED 명령 전송이 이 구간 안에 있으므로 '결정→LED 명령' 지연의 상한값이다. 9600 baud에서 2바이트 전송은 약 2 ms다."
- 발표 8쪽 목표 **"제어 결정 후 LED 작동 지연 ≤ 2.0 s"**와 측정값(중앙값/p95/최대)을 나란히 적습니다.
- 측정은 브라우저 대신 측정 스크립트가 0.1초마다 요청을 보낸 결과라고 밝힙니다. 시스템 코드는 바꾸지 않았다는 점도 함께 씁니다.
- **실시간 시험의 AI vs Rule 결과**는 어려운 상황을 섞은 30회짜리라 n이 작습니다. 주 결과(V1 6,000회)와 섞지 말고 "하드웨어 연결 상태에서의 동작 확인"으로만 씁니다.
- **'측정 → 조정' 사례(C5):** 실패 로그 F01(대기 후 fail-safe 미해제 → R을 먼저 보내도록 수정)을 "로그에서 발견 → 원인 → 수정 → 재테스트" 형식으로 쓰고, 재테스트 결과를 이번 측정으로 채웁니다.

## 8. 체크리스트
- [ ] 배선 사진, 배선 테스트 통과
- [ ] 30회 시험 완료 (`trials.csv` completed 30행 이상)
- [ ] 60분 이상 무인 운영 완료 (`run_meta.json` total_s ≥ 3600) + 시작/종료 사진
- [ ] fail-safe 테스트 5건 영상과 기록표
- [ ] F01 수정 전/후 영상 2개
- [ ] `summary.md` 2개(30회, 60분), 그래프, 루프 로그 샘플과 열 정의
- [ ] 실패 로그 `[측정 후 기입]` 칸 채우기, 측정 중 새로 생긴 문제 추가
- [ ] `server_console.txt`의 REJECT 줄 확인
- [ ] 모든 결과 파일을 지우와 수아에게 전달, 레포 `measurement/`에 커밋 (정현우)
