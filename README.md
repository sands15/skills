# skills

Claude Code용 스킬 모음.

## 목록

| 스킬 | 설명 | 함께 쓰는 스킬 |
|---|---|---|
| [dataset-design-review](dataset-design-review/) | 모델 학습 전에 데이터셋 설계를 검증한다. 정답(잘한 예)만 있으면 되는지, 실패·실수까지 라벨링해 넣어야 하는지를 비슷한 모델들의 데이터셋을 근거로 정한다. 그다음 계획기(Claude Opus 5.5)와 반박자(Claude Sonnet 5.5 xhigh)가 Anthropic API로 반박을 주고받아, 치명적 결함이 3번 연속 안 나올 때까지 다듬는다. 한 라운드에 관점이 다른 반박자 3명과 계획기 자기 반박이 동시에 돈다. | interview-me skill 사용([GitHub](https://github.com/addyosmani/agent-skills)) |
| [print-design](print-design/) | 3D 프린터로 뽑을 부품을 설계하는 절차. 그리기 전에 의도를 확인해 저장하고, 처음부터 설계·기존 모델 수정·두 모델 엮기·실패한 것 고치기를 가려서 한다. 무엇이 틀리면 실패하는지 먼저 뽑아, 물리 계산(링크가 받치는 힘이 0이 되는 각도, 관절의 옆 방향 헐거움, 팔·핀·걸쇠 강도)과 몇 분짜리 시험 조각으로 지운 뒤 본 부품을 만든다. 파일을 주기 전에는 판에 닿는지, 첫 층 조각 수, 서포트, 온도와 함께 허공을 건너는 다리(바닥 홈 천장 등)의 길이·줄 굵기·위에 얹힌 단단한 층 두께를 3mf와 G-code에서 확인한다. 출력 중 사진이 오면 계속 둘지 멈출지부터 G-code 근거로 답한다. | interview-me skill 사용([GitHub](https://github.com/addyosmani/agent-skills)) |

## 설치

스킬 폴더를 `~/.claude/skills/` 아래에 복사한다.

## dataset-design-review 실행에 필요한 것

- Python 3.10 이상, `pip install anthropic`
- 환경 변수 `ANTHROPIC_API_KEY`
- 실행: `python dataset-design-review/scripts/debate.py --brief brief.md --out <폴더>`. 처음엔 `--dry-run`으로 API를 부르지 않고 확인할 수 있다.
- 비용·시간: 쉬운 과제는 약 3달러·20분. 어려운 과제(수박게임 가치망, 6라운드)는 약 20달러·70분. 웹 검색 별도
- 중간에 끊기면 같은 명령에 `--resume`을 붙여 이어 간다

## print-design 실행에 필요한 것

- Python 3.10 이상. 계산·점검 스크립트(`fourbar_sweep.py`, `play_at_tip.py`, `beam_check.py`, `check_3mf_bed.py`, `check_gcode.py`, `apply_profile.py`)는 표준 라이브러리만 쓴다
- 시험 조각 생성(`make_coupon.py`)과 버전 비교(`mesh_diff.py`)는 `pip install manifold3d numpy`
- 슬라이스 확인은 Bambu Studio 명령줄을 쓴다(G-code 읽기는 OrcaSlicer 형식도 된다)
- `profiles/`의 출력 프로필과 오버행 30도 기준은 만든 사람의 Bambu Lab A1 기준이다. 자기 장비에 맞게 바꿔 쓴다
