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


def choose_output(text: str, context: str = None) -> str:
    """음성(voice)인지 화면(screen)인지. context는 대화의 표시: voice(차 안·음성 대화), typed(글로 묻고 글로 읽음), None(모름)."""
    t = re.sub(r"\s+", "", text)
    if OUTPUT["voice"].search(t) or context == "voice":
        return "voice"
    return "screen" if OUTPUT["screen"].search(t) or context == "typed" else "voice"
