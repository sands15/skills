"""데이터셋 설계 반박 반복을 Anthropic API로 돌린다.

계획기(Claude Opus 5.5)가 비슷한 모델 사례를 웹 검색으로 확인해 명세를 쓰고,
라운드마다 관점이 다른 반박자 --parallel명(기본 3, Claude Sonnet 5.5 xhigh, 매번 새 대화)과
계획기 자기 반박을 동시에 부른다. 치명적 주장이 있으면 계획기가 재반박하고 명세를 바꿀 부분만 고친다.
치명적 결함을 못 찾은 독립 반박자가 연속 --needed명이면 멈춘다(기본 3 = 통과 라운드 하나).

  python debate.py --brief brief.md --out <폴더> [--parallel 3] [--max-rounds 10] [--needed 3] [--dry-run]

brief.md: 모델이 하는 일(1단계), 지금 데이터 측정(4단계), 알고 있는 제약을 적은 글.
결과: <폴더>/report.md(7단계 보고서), <폴더>/log.jsonl(모든 호출 원문), <폴더>/usage.json(토큰 사용량)

인증: 환경 변수 ANTHROPIC_API_KEY(이름이 다르면 --key-env로 지정).
API 주소는 https://api.anthropic.com 으로 고정(ANTHROPIC_BASE_URL이 다른 곳을 가리켜도 따르지 않음).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PLANNER_MODEL = "claude-opus-5-5"
CRITIC_MODEL = "claude-sonnet-5-5"  # 날카로운 지시문 뒤 비교(2026-12-02): Opus xhigh와 호출당 치명적 주장 수가 같고 비용은 절반
API_BASE = "https://api.anthropic.com"
BETAS = ["server-side-fallback-2026-07-01"]  # 안전 분류기가 거절하면 서버가 다른 모델로 이어서 처리
WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 8}
PERSONAS = [
    "머신러닝 실무자(학습이 실제로 돌아가는지, 무엇을 배우게 되는지)",
    "평가·통계 전문가(검증 방식, 누수, 표본 수, 지표가 쓰임과 맞는지)",
    "그 분야 전문가(이 문제에서 실제로 무엇이 성패를 가르는지)",
    "데이터 수집·라벨링 담당(라벨을 실제로 그렇게 만들 수 있는지, 편향이 어디서 끼는지)",
    "배포 후 망가지는 장면을 상상하는 사람(이 데이터로 학습한 모델이 실전에서 어떻게 틀리는지)",
]
SKILL_DIR = Path(__file__).resolve().parent.parent

FATAL_DEF = (
    "치명적 결함은 데이터셋 결정에 걸린 것만 해당한다: 데이터 구성(정답만인가 실패 포함인가, 무엇을 모으나), 라벨 정의, "
    "학습·평가 분할과 누수, 불균형 처리, 평가 지표가 실제 쓰임과 맞는가, 독립 표본 수. "
    "체결·시뮬레이터 구현, 운영 절차, 배포 관문, 모델 구조, 특징 가공 세부 같은 주변 시스템의 결함은 아무리 커도 MAJOR 이하로 적는다"
    "(보고서의 '남은 위험'으로 간다). 이미 명세에 반영된 내용을 더 자세히 하라는 지적도 치명적이 아니다. "
    "단, 원본에서 라벨·정답을 뽑는 변환(문턱·필터·자르기·자동 라벨러·정제 규칙)은 구현 세부가 아니라 라벨 정의다. "
    "그 변환이 원본의 특정 내용(연한 획, 작은 물체 등)을 체계적으로 지우거나 바꾸면, 대부분 표본이 멀쩡해도 치명적이다. "
    "그 범위 안에서: 이대로 학습하면 모델이 본래 쓰임에서 실패하거나, 평가가 그 실패를 못 잡게 만드는 결함. "
    "예: 결정에 필요한 상태·라벨이 데이터에 없음, 라벨이 엉뚱한 양을 잼, 학습·평가 누수, 불균형으로 신호가 묻힘, "
    "배포 분포와 다름, 독립 표본이 너무 적어 외우기만 함, 평가 지표가 실제 쓰임(예: 같은 상황의 후보끼리 비교)과 다름. "
    "비율·하이퍼파라미터 같은 조정 문제와 효율 문제는 치명적이지 않다. "
    "과제 설명에 확정된 쓰임·범위가 있으면 그 범위 안의 결함만 치명적이다. 범위 밖(확정하지 않은 다른 쓰임, "
    "범위 밖으로 정한 위험)의 결함은 MAJOR 이하로 적는다."
)


def obj(props: dict, req: list) -> dict:
    return {"type": "object", "properties": props, "required": req, "additionalProperties": False}


S = {"type": "string"}
DRAFT_SCHEMA = obj({
    "decision": S, "job": S,
    "precedents": {"type": "array", "items": obj(
        {k: S for k in ("name", "similarity", "data", "labels", "imbalance", "source")},
        ["name", "similarity", "data", "labels", "imbalance", "source"])},
    "spec": S, "pilot": S,
}, ["decision", "job", "precedents", "spec", "pilot"])
CRITIC_SCHEMA = obj({
    "precedent_review": S,
    "flaws": {"type": "array", "items": obj({
        "severity": {"type": "string", "enum": ["FATAL", "MAJOR", "MINOR"]},
        "title": S, "what_breaks": S, "failure_scenario": S, "evidence": S, "reraises": S,
    }, ["severity", "title", "what_breaks", "failure_scenario", "evidence", "reraises"])},
    "riskiest_assumption": S,
}, ["precedent_review", "flaws", "riskiest_assumption"])
SELF_SCHEMA = obj({"weakest_assumption": S, "found_fatal": {"type": "boolean"}, "description": S},
                  ["weakest_assumption", "found_fatal", "description"])
# 명세 전체를 다시 쓰면 느려서, 바꿀 부분만 (원문, 새 글) 쌍으로 받는다. 크게 바꿀 때만 spec_full을 쓴다.
REVISE_SCHEMA = obj({
    "responses": {"type": "array", "items": obj({
        "title": S, "decision": {"type": "string", "enum": ["accept", "reject"]}, "reason": S,
    }, ["title", "decision", "reason"])},
    "edits": {"type": "array", "items": obj({"old": S, "new": S}, ["old", "new"])},
    "spec_full": S, "decision": S, "pilot": S, "changelog": S,
}, ["responses", "edits", "spec_full", "decision", "pilot", "changelog"])
FULL_SCHEMA = obj({"spec": S}, ["spec"])


class Runner:
    def __init__(self, out: Path, dry: bool, key: str | None, critic_model: str = CRITIC_MODEL):
        self.out = out
        self.critic_model = critic_model
        self.dry = dry
        self.usage = {"planner": {"in": 0, "out": 0, "cache_read": 0, "calls": 0},
                      "critic": {"in": 0, "out": 0, "cache_read": 0, "calls": 0}}
        self.lock = threading.Lock()  # 반박자 여럿과 자기 반박을 동시에 부르므로 기록·집계를 잠근다
        if not dry:
            import anthropic  # noqa: PLC0415

            self.anthropic = anthropic
            self.client = anthropic.Anthropic(base_url=API_BASE, api_key=key)

    def log(self, rec: dict):
        with self.lock, open(self.out / "log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def call(self, role: str, system: str, user: str, schema: dict, web: bool, effort: str, tag: str = "") -> dict | None:
        model = PLANNER_MODEL if role == "planner" else self.critic_model
        if self.dry:
            self.log({"role": role, "tag": tag, "model": model, "dry_run": True, "system": system, "user": user})
            say(f"[시험 모드] {role}({model}) 프롬프트 {len(system) + len(user):,}자")
            return None
        messages = [{"role": "user", "content": user}]
        # 캐시는 쓰지 않는다: 호출마다 응답 형식(스키마)·사고 수준·관점이 달라 앞부분이 같지 않고,
        # 반박자들은 동시에 출발해 서로의 캐시를 못 읽는다. 실제 실행에서 캐시 읽기 0이었고 쓰기 비용(1.25배)만 냈다.
        sys_blocks = system
        kwargs = dict(model=model, max_tokens=128000, betas=BETAS, fallbacks="default", system=sys_blocks,
                      thinking={"type": "adaptive"},
                      output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
        if web:
            kwargs["tools"] = [WEB_SEARCH]
        for _ in range(8):
            try:
                with self.client.beta.messages.stream(messages=messages, **kwargs) as stream:
                    msg = stream.get_final_message()
            except self.anthropic.RateLimitError as e:
                wait = int(e.response.headers.get("retry-after", "30"))
                say(f"  요청 한도: {wait}초 기다림")
                time.sleep(wait)
                continue
            with self.lock:
                u = self.usage[role]
                u["in"] += msg.usage.input_tokens + (getattr(msg.usage, "cache_creation_input_tokens", 0) or 0)
                u["cache_read"] += getattr(msg.usage, "cache_read_input_tokens", 0) or 0
                u["out"] += msg.usage.output_tokens
                u["calls"] += 1
            self.log({"role": role, "tag": tag, "effort": kwargs["output_config"]["effort"], "model": msg.model,
                      "stop_reason": msg.stop_reason,
                      "content": [b.to_dict() for b in msg.content], "request_id": getattr(msg, "_request_id", None),
                      "id": msg.id})
            if msg.stop_reason == "pause_turn":  # 웹 검색이 길어 멈추면 이어서 보낸다
                messages = messages + [{"role": "assistant", "content": msg.content}]
                continue
            if msg.stop_reason == "refusal":
                raise RuntimeError(f"{role} 호출이 거절됨: {getattr(msg.stop_details, 'category', None)}")
            if msg.stop_reason == "max_tokens":
                # 높은 사고 수준에서 생각만 하다 한도에 닿는 일이 있다(Sonnet xhigh에서 실제로 남). 한 단계 낮춰 처음부터 다시 부른다.
                lower = {"max": "xhigh", "xhigh": "high", "high": "medium"}.get(kwargs["output_config"]["effort"])
                if not lower:
                    raise RuntimeError(f"{role} 출력이 max_tokens에서 잘림")
                say(f"  {tag or role}: 출력 한도에 닿아 사고 수준을 {lower}로 낮춰 다시 부름")
                kwargs["output_config"] = dict(kwargs["output_config"], effort=lower)
                messages = [{"role": "user", "content": user}]
                continue
            texts = [b.text for b in msg.content if b.type == "text"]
            if not texts:
                raise RuntimeError(f"{role} 응답에 글이 없음")
            return json.loads(texts[-1])
        raise RuntimeError(f"{role} 호출이 끝나지 않음")


def say(msg: str):
    print(time.strftime("%H:%M:%S"), msg, flush=True)  # 시각을 남겨 남은 시간을 셈할 수 있게


def planner_system() -> str:
    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    prec = (SKILL_DIR / "references" / "precedents.md").read_text(encoding="utf-8")
    return ("너는 데이터셋 설계를 맡은 계획기다. 아래 스킬 문서의 판단 기준과 함정 목록을 따른다. "
            "비슷한 모델 사례는 사례집에서 출발하되 웹 검색으로 출처를 확인하고, 확인 못 한 세부는 '확인 안 됨'으로 적는다. "
            "출처를 지어내지 않는다. 답은 한국어로.\n\n"
            f"{FATAL_DEF}\n\n=== 스킬 문서 ===\n{skill}\n\n=== 사례집 ===\n{prec}")


def critic_system(persona: str) -> str:
    return (f"너는 데이터셋 설계를 검토하는 반박자다. 이번 관점: {persona}. "
            "목표는 학습 데이터 명세에서 치명적 결함을 찾는 것이다. 칭찬이나 다듬기는 하지 않는다. "
            "명세를 글자 그대로 따라 실제로 데이터를 만들고 학습·평가하면 무슨 일이 생기는지 끝까지 따라가라. "
            "어떤 후보·상태·라벨이 빠지는지, 평가에서 무엇이 집계되지 않는지 구체적으로 확인하라. "
            "데이터셋 결정(구성·라벨·분할·불균형·평가 지표·표본 수)에 걸린 결함은 MAJOR로 낮춰 매기지 말고 FATAL로 적는다. "
            "과제 설명의 '열린 질문'은 확인된 사실이 아니니 그대로 믿지 말고 공격하라. 라벨 손상은 평균이 아니라 최악 표본으로 판단하라. "
            "근거가 기억에 의존하면 그렇다고 밝힌다. 답은 한국어로.\n\n" + FATAL_DEF)


def cell(x: str) -> str:
    return str(x).replace("|", "/").replace("\n", " ")


def history_table(rounds: list) -> str:
    if not rounds:
        return "없음"
    lines = ["| 라운드 | 관점 | 치명적 주장 | 처리 | 판정 |", "|---|---|---|---|---|"]
    for r in rounds:
        fatal = "; ".join(x["title"] for x in r["fatal_claims"]) or "없음"
        proc = "; ".join(f"{x['title']}: {'수용' if x['decision'] == 'accept' else '기각'} - {x['reason']}"
                         for x in r["fatal_responses"]) or "-"
        lines.append("| " + " | ".join(cell(c) for c in (r["round"], r["persona"], fatal, proc, r["verdict"])) + " |")
    return "\n".join(lines)


def precedent_table(prec: list) -> str:
    lines = ["| 사례 | 비슷한 점·다른 점 | 데이터 구성 | 라벨 | 불균형 처리 | 출처 |", "|---|---|---|---|---|---|"]
    for p in prec:
        lines.append("| " + " | ".join(cell(p.get(k, "")) for k in
                                        ("name", "similarity", "data", "labels", "imbalance", "source")) + " |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-rounds", type=int, default=10)
    ap.add_argument("--needed", type=int, default=3)
    ap.add_argument("--key-env", default="ANTHROPIC_API_KEY", help="키가 든 환경 변수 이름")
    ap.add_argument("--dry-run", action="store_true", help="API를 부르지 않고 프롬프트 조립만 확인")
    ap.add_argument("--critic-model", default=CRITIC_MODEL)
    ap.add_argument("--critic-effort", default="xhigh")
    ap.add_argument("--slow", action="store_true", help="재반박 때도 웹 검색·높은 사고 수준(느림). 기본은 빠른 모드")
    ap.add_argument("--resume", action="store_true", help="<폴더>/checkpoint.json에서 이어 간다")
    ap.add_argument("--parallel", type=int, default=3, help="한 라운드에 동시에 부르는 반박자 수(관점이 서로 다름)")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    brief = Path(args.brief).read_text(encoding="utf-8")
    key = os.environ.get(args.key_env)
    if not key and sys.platform == "win32":
        # 앱이 켜진 뒤 등록한 사용자·시스템 변수는 이 프로세스에 안 보이므로 레지스트리에서 직접 읽는다
        import winreg  # noqa: PLC0415

        for hive, path in ((winreg.HKEY_CURRENT_USER, "Environment"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(hive, path) as k:
                    key = winreg.QueryValueEx(k, args.key_env)[0]
                    break
            except OSError:
                continue
    key = key.strip() if key else key  # 붙여 넣을 때 따라온 줄바꿈이 있으면 헤더가 깨져 "연결 오류"로 보인다
    if not args.dry_run and not key:
        print(f"환경 변수 {args.key_env}에 키가 없습니다.", file=sys.stderr)
        sys.exit(2)
    run = Runner(out, args.dry_run, key, args.critic_model)
    psys = planner_system()

    ckpt_path = out / "checkpoint.json"
    ck = json.loads(ckpt_path.read_text(encoding="utf-8")) if args.resume and ckpt_path.exists() else None
    if ck:
        run.usage = ck["usage"]
        say(f"중간 저장에서 이어 감: 라운드 {len(ck['rounds']) + 1}부터")
    else:
        say("1) 계획기: 사례 확인과 명세 초안")
    draft = ck["state"] if ck else run.call("planner", psys, "다음 학습 과제의 데이터셋을 설계하라. 비슷한 모델 사례를 3개 이상 확인해 근거로 쓴다.\n\n"
                     f"=== 과제 설명 ===\n{brief}", DRAFT_SCHEMA, web=True, effort="high") or {
        "decision": "(시험)", "job": "(시험)", "precedents": [], "spec": "(시험 명세)", "pilot": "(시험)"}
    state = dict(draft)

    # 한 라운드 = 서로 다른 관점의 반박자 P명 + 계획기 자기 반박을 동시에 부른다.
    # 치명적 주장도 자기 반박 치명도 없으면 명세를 고칠 일이 없으니 재반박 호출을 건너뛴다.
    # 연속 통과는 "치명적 결함을 못 찾은 독립 반박자 수"로 센다(통과 라운드 하나 = P번 통과).
    P = max(1, args.parallel)
    rounds, streak, status, pi = [], 0, "max_rounds", 0
    if ck:
        rounds, streak, pi = ck["rounds"], ck["streak"], ck["pi"]

    def save_ckpt():  # 라운드마다 저장해 두면 중간에 끊겨도 --resume으로 이어 간다
        ckpt_path.write_text(json.dumps({"state": state, "rounds": rounds, "streak": streak, "pi": pi,
                                         "usage": run.usage}, ensure_ascii=False, indent=1), encoding="utf-8")
    save_ckpt()
    for rnd in range(len(rounds) + 1, args.max_rounds + 1):
        personas = [PERSONAS[(pi + i) % len(PERSONAS)] for i in range(P)]
        pi += P
        shorts = [p.split("(")[0] for p in personas]
        say(f"2) 라운드 {rnd} ({', '.join(shorts)}): 반박자 {P}명 + 자기 반박 동시")
        hist = history_table(rounds)
        crit_user = (
            f"## 모델이 하는 일\n{state['job']}\n\n## 비슷한 모델들의 근거\n{precedent_table(state['precedents'])}\n\n"
            f"## 과제 설명(지금 데이터 측정 포함)\n{brief}\n\n## 현재 명세\n{state['spec']}\n\n"
            f"## 지금까지의 반박 기록\n{hist}\n"
            "기각된 주장을 다시 낼 수 있다. 다만 기각 근거를 반박하는 새 근거가 있어야 하고, reraises에 그 제목을 적는다.\n\n"
            "할 일: 1) 근거로 든 모델이 정말 비슷한지 따져라. 2) 결함을 등급(FATAL/MAJOR/MINOR)과 함께 찾아라. "
            "FATAL이 없으면 flaws에 FATAL을 넣지 말고 riskiest_assumption에 가장 위험한 가정을 적어라.")
        self_user = (
            f"## 현재 결정\n{state['decision']}\n\n## 현재 명세\n{state['spec']}\n\n## 과제 설명\n{brief}\n\n"
            f"## 지금까지의 반박 기록\n{hist}\n\n"
            "할 일: 반박자가 놓칠 만한 치명적 결함을 네가 직접 찾아라. 명세를 글자 그대로 따라 데이터를 만들고 학습·평가하는 과정을 끝까지 따라가, "
            "가장 약한 가정 하나를 골라 공격하라. found_fatal=true는 위의 치명적 결함 정의(데이터셋 결정에 걸린 것)를 그대로 만족하고 "
            "지금 명세로는 모델이 실패하는 경우에만 쓴다. 주변 시스템 문제나 더 자세히 할 점은 found_fatal=false로 두고 description에 적는다.")
        empty_crit = {"precedent_review": "", "flaws": [], "riskiest_assumption": ""}
        with ThreadPoolExecutor(max_workers=P + 1) as ex:
            cfuts = [ex.submit(run.call, "critic", critic_system(p), crit_user, CRITIC_SCHEMA, False,
                               args.critic_effort, s) for p, s in zip(personas, shorts)]
            sfut = ex.submit(run.call, "planner", psys, self_user, SELF_SCHEMA, False, "high", "자기 반박")
            crits, ok = [], []
            for f, s in zip(cfuts, shorts):
                try:
                    crits.append(f.result() or empty_crit)
                    ok.append(s)
                except Exception as e:  # 반박자 하나가 실패해도 라운드는 계속한다. 실패한 반박자는 통과로 세지 않는다
                    say(f"   반박자({s}) 실패: {e}")
                    crits.append(empty_crit)
            sa = sfut.result() or {"weakest_assumption": "", "found_fatal": False, "description": ""}
        fatal = [dict(f, persona=s) for c, s in zip(crits, shorts) for f in c["flaws"] if f["severity"] == "FATAL"]
        say(f"   치명적 주장 {len(fatal)}개(응답한 반박자 {len(ok)}/{P}명), 자기 반박 {'치명적' if sa['found_fatal'] else '없음'}")

        rev = {"responses": [], "changelog": ""}
        if fatal or sa["found_fatal"]:
            say("   계획기: 재반박·명세 수정")
            reviews = "\n\n".join(f"### 반박자 {i + 1} ({p})\n{json.dumps(c, ensure_ascii=False, indent=1)}"
                                  for i, (p, c) in enumerate(zip(personas, crits)) if p.split("(")[0] in ok)
            rev = run.call("planner", psys, (
                f"## 현재 결정\n{state['decision']}\n\n## 현재 명세\n{state['spec']}\n\n## 과제 설명\n{brief}\n\n"
                f"## 지금까지의 반박 기록\n{hist}\n\n## 이번 반박자들의 검토\n{reviews}\n\n"
                f"## 네 자기 반박\n{json.dumps(sa, ensure_ascii=False, indent=1)}\n\n"
                "할 일:\n1) FATAL 주장마다 수용(명세를 고침) 또는 기각(구체적 근거: 숫자·사례·논리. '동의하지 않는다'만으로는 안 됨)을 정하라. "
                "여러 반박자가 같은 결함을 냈으면 하나로 묶어 답해도 되지만 title은 각 주장의 제목을 그대로 쓴다. "
                "MAJOR/MINOR는 고칠 만하면 반영하되 responses에는 FATAL만 적는다. "
                "단, MAJOR라도 라벨·정답이 원본과 다르다는 증거가 붙었거나, 지난 라운드에 나온 쟁점이거나, "
                "'대부분 표본은 괜찮다'며 낮췄는데 손상이 특정 종류의 내용에 몰려 있으면 FATAL처럼 responses에 수용/기각과 근거를 적는다. "
                "'나중에 비교할 후보'로 미루는 것은 처리가 아니다.\n"
                "2) 자기 반박에서 치명적 결함을 찾았으면 그것도 고친다.\n"
                "3) 명세 수정은 edits에 (old: 현재 명세에서 그대로 복사한 원문 구간, new: 바꿀 글) 쌍으로 적는다. "
                "old는 명세 안에 정확히 한 번 나오는 구간이어야 한다. 새 절을 넣을 때는 바로 앞 구간을 old로 잡고 new에 그 구간+새 절을 쓴다. "
                "명세 절반 이상을 바꿀 때만 spec_full에 전체를 넣고, 아니면 spec_full은 빈 문자열로 둔다.\n"
                "4) decision에는 데이터셋 결정 한두 문장만 쓴다(라운드 진행 상황·판정은 쓰지 않는다). pilot은 고친 전체를 쓴다."),
                REVISE_SCHEMA, web=args.slow, effort="high" if args.slow else "medium") or {
                "responses": [], "edits": [], "spec_full": "", "decision": state["decision"],
                "pilot": state["pilot"], "changelog": ""}
            spec, failed = apply_edits(state["spec"], rev["edits"], rev["spec_full"])
            if failed:
                say(f"   수정 {len(failed)}곳이 명세와 안 맞아 전체를 다시 받음")
                full = run.call("planner", psys, (
                    f"## 현재 명세\n{state['spec']}\n\n## 적용하려던 수정\n{json.dumps(rev['edits'], ensure_ascii=False, indent=1)}\n\n"
                    "위 수정을 모두 반영한 명세 전체를 spec에 넣어라. 다른 곳은 바꾸지 않는다."),
                    FULL_SCHEMA, web=False, effort="low")
                spec = full["spec"] if full else spec
            state.update(decision=rev["decision"], spec=spec, pilot=rev["pilot"])

        accepted = [r for r in rev["responses"] if r["decision"] == "accept"]
        # 이전에 기각된 주장을 다시 냈는데 또 기각했을 때만 사용자에게 넘긴다(수용됐던 쟁점이 다시 나온 건 해당 없음)
        prev_rejected = {x["title"] for r0 in rounds for x in r0["fatal_responses"] if x["decision"] == "reject"}
        rejected_again = [f for f in fatal if f.get("reraises") and f["reraises"] in prev_rejected and any(
            r["title"] == f["title"] and r["decision"] == "reject" for r in rev["responses"])]
        clean = not accepted and not sa["found_fatal"] and bool(ok)
        streak = streak + len(ok) if clean else 0
        rounds.append({"round": rnd, "persona": ", ".join(shorts), "fatal_claims": fatal,
                       "fatal_responses": rev["responses"], "self_attack": sa, "verdict": "통과" if clean else "수정",
                       "streak": streak, "changelog": rev["changelog"],
                       "precedent_review": " / ".join(c["precedent_review"] for c in crits)})
        say(f"   판정: {'통과' if clean else '수정'}(연속 통과 {streak})")
        save_ckpt()
        if rejected_again:
            status = "needs_user"
            break
        if streak >= args.needed:
            status = "done"
            break

    write_report(out, state, rounds, status, brief)
    (out / "usage.json").write_text(json.dumps(run.usage, ensure_ascii=False, indent=1), encoding="utf-8")
    say(f"끝: {status}, 라운드 {len(rounds)}번, 보고서 {out / 'report.md'}")


def apply_edits(spec: str, edits: list, spec_full: str) -> tuple[str, list]:
    """(원문, 새 글) 쌍을 차례로 적용한다. 원문이 정확히 한 번 나오지 않는 수정은 failed로 돌려준다."""
    if spec_full.strip():
        return spec_full, []
    failed = []
    for e in edits:
        if spec.count(e["old"]) == 1 and e["old"]:
            spec = spec.replace(e["old"], e["new"])
        else:
            failed.append(e)
    return spec, failed


def write_report(out: Path, state: dict, rounds: list, status: str, brief: str):
    status_text = {"done": "치명적 결함 없는 라운드 연속 달성", "max_rounds": "최대 라운드에 닿아 멈춤(풀리지 않은 쟁점 있음)",
                   "needs_user": "같은 쟁점이 다시 기각되어 사용자 판단 필요"}[status]
    lines = ["| 라운드 | 관점 | 치명적 주장 | 처리(수용/기각과 근거) | 자기 반박 | 판정 | 연속 통과 |",
             "|---|---|---|---|---|---|---|"]
    for r in rounds:
        fatal = "; ".join(f["title"] for f in r["fatal_claims"]) or "없음"
        proc = "; ".join(f"{x['title']}: {'수용' if x['decision'] == 'accept' else '기각'} - {x['reason']}"
                         for x in r["fatal_responses"]) or "-"
        sa = r["self_attack"]
        selfa = ("치명적: " if sa["found_fatal"] else "") + (sa["description"] or sa["weakest_assumption"])
        lines.append("| " + " | ".join(cell(c) for c in (r["round"], r["persona"], fatal, proc, selfa,
                                                          r["verdict"], r["streak"])) + " |")
    log_table = "\n".join(lines)
    (out / "report.md").write_text(f"""# 데이터셋 설계

상태: {status_text}

## 결정 한 줄
{state['decision']}

## 모델이 하는 일
{state['job']}

## 비슷한 모델들의 데이터
{precedent_table(state['precedents'])}

## 과제 설명(사용자·측정)
{brief}

## 명세
{state['spec']}

## 반박 기록
{log_table}

## 남은 위험과 먼저 해 볼 작은 실험
{state['pilot']}
""", encoding="utf-8")


if __name__ == "__main__":
    main()
