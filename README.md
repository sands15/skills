# skills

Claude Code용 스킬 모음.

## 목록

| 스킬 | 설명 | 함께 쓰는 스킬 |
|---|---|---|
| [dataset-design-review](dataset-design-review/) | 모델 학습 전에 데이터셋 설계를 검증한다. 정답(잘한 예)만 있으면 되는지, 실패·실수까지 라벨링해 넣어야 하는지를 비슷한 모델들의 데이터셋을 근거로 정한다. 그다음 계획기(Claude Opus 5.5)와 반박자(Claude Sonnet 5.5)가 Anthropic API로 번갈아 반박해, 치명적 결함이 3번 연속 안 나올 때까지 다듬는다. | interview-me skill 사용([GitHub](https://github.com/addyosmani/agent-skills)) |

## 설치

스킬 폴더를 `~/.claude/skills/` 아래에 복사한다.

## dataset-design-review 실행에 필요한 것

- Python 3.10 이상, `pip install anthropic`
- 환경 변수 `ANTHROPIC_API_KEY`
- 실행: `python dataset-design-review/scripts/debate.py --brief brief.md --out <폴더>`. 처음엔 `--dry-run`으로 API를 부르지 않고 확인할 수 있다.
- 비용: 한 번에 약 3달러(라운드 4번 기준, 웹 검색 별도)
