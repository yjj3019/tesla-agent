"""SKILL.md 1절(발동과 모드 결정)의 검증용 구현. 규칙은 SKILL.md의 ```triggers 블록에서 읽는다."""
import re
from pathlib import Path

_SKILL = Path(__file__).with_name("SKILL.md")
NEGATE_PREFIX = re.compile(r".*(말고|빼고|대신)")
CANCEL_SUFFIX = re.compile(r"(지마|그만|취소)$")


def load_rules(text=None, block="triggers"):
    text = text if text is not None else _SKILL.read_text(encoding="utf-8")
    m = re.search(rf"```{block}\n(.*?)```", text.replace("\r\n", "\n"), re.S)
    if not m:
        raise ValueError(f"SKILL.md에 ```{block} 블록 없음")
    rules = []
    for line in m.group(1).splitlines():
        if line.strip():
            mode, rx = (x.strip() for x in line.split(":", 1))
            rules.append((mode, re.compile(rx)))
    return rules


RULES = load_rules()
OUTPUT = dict(load_rules(block="output"))
CORE = dict(load_rules(block="length"))["core"]
PRIORITY = load_rules(block="priority")


def classify(text: str):
    """route / nearby / auto, 해당 없으면 None."""
    t = re.sub(r"\s+", "", text)
    t = NEGATE_PREFIX.sub("", t)
    if CANCEL_SUFFIX.search(t):
        return None
    for mode, rx in RULES:
        if rx.search(t):
            return mode
    return None


def is_core(text: str) -> bool:
    """짧은 답(3-G)을 달라는 말인지. 부정과 취소는 classify와 같다('짧게 말고 자세히', '짧게 하지 마')."""
    t = NEGATE_PREFIX.sub("", re.sub(r"\s+", "", text))
    return not CANCEL_SUFFIX.search(t) and bool(CORE.search(t))


def choose_priority(text: str):
    """highway_plan_route의 priority에 넣을 값(SKILL.md 2-2). 사용자가 길 종류를 말하지 않았으면 None(넣지 않는다 = 추천 경로).
    '경부고속도로로'처럼 노선 이름에 붙은 것과 가려야 해서 띄어쓰기를 지우지 않는다."""
    t = NEGATE_PREFIX.sub("", text)
    return next((k for k, rx in PRIORITY if rx.search(t)), None)


def choose_output(text: str, context: str = None, last: str = None) -> str:
    """음성(voice)인지 화면(screen)인지. last는 이 대화에서 앞서 답한 형식.
    context는 대화의 표시: voice(차 안·음성 대화·네비 목적지를 씀), typed(앱의 글 대화라는 표시가 있음), None(모름).
    질문이 글자로 보인다는 것만으로는 typed가 아니다. 차에서 말한 질문도 글자로 바뀌어 들어온다."""
    t = re.sub(r"\s+", "", text)
    if OUTPUT["voice"].search(t) or context == "voice":
        return "voice"
    if OUTPUT["screen"].search(t):
        return "screen"
    if last:
        return last
    return "screen" if context == "typed" else "voice"
