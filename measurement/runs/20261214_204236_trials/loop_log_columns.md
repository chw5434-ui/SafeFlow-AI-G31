# Loop log 열 정의

| 열 | 정의 |
|---|---|
| `run_id` | 측정 실행 ID (날짜_시각_모드) |
| `trial` | 실행 안에서의 시험 번호 |
| `cycle` | 시험 안에서의 루프 사이클 번호 (0.1초마다 1 증가) |
| `wall_time` | 사이클 시작 시각 (로컬 시간, ms) |
| `t_run_s` | 측정 시작 후 경과 시간 (s) |
| `scenario` | 보행 시나리오 (normal/stops/slow/long_stop/reverse/combined) |
| `traffic` | 교통량 조건 (low/high) |
| `ped_type` | 보행자 유형 (adult/elderly/child/limited_mobility) |
| `count` | 보행자 수 |
| `seed` | 보행 궤적 생성 seed (재현용) |
| `controller` | LED에 반영되는 제어 방식 (ai) |
| `phase` | 신호 단계 (approach/yellow/all_red_in/walk/done) |
| `sim_time_s` | 시뮬레이션 시간 (s) |
| `walk_elapsed_s` | 보행 신호 시작 후 경과 시간 (s) |
| `led_code` | 이번 사이클에 LED로 보낸 신호 (G 차량녹색, Y 황색, R 전체적색, W 보행녹색) |
| `code_changed` | 직전 사이클 대비 신호가 바뀌었으면 1 |
| `ai_pred_s` | AI(Random Forest) 예측 잔여 횡단시간 (s, 1초마다 갱신) |
| `rule_pred_s` | 섀도 베이스라인(거리÷속도) 예측 잔여시간 (s) - LED에는 반영되지 않음 |
| `ai_left_s` | AI 방식의 남은 보행 보호시간 (s) |
| `ai_extensions` | AI 방식의 누적 연장 횟수 |
| `ai_override` | Safety Override 작동 중이면 1 (보호시간 만료 후에도 보행자가 남음) |
| `active_pedestrians` | 횡단보도에 남아 있는 보행자 수 |
| `vehicle_queue` | 대기 차량 수 |
| `step_latency_ms` | 제어 1사이클 처리 시간: 요청→특성 갱신→RF 추론→결정→LED 명령 전송→응답 (ms) |
| `cycle_period_ms` | 직전 사이클과의 간격 (목표 100 ms) |
| `interlock_violation` | 보행 미완료 상태에서 차량 녹색이면 1 (항상 0이어야 함) |
| `error` | 요청 실패 시 오류 메시지 (정상이면 빈칸) |
