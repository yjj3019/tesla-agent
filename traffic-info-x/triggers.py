"""SKILL.md의 트리거 규칙 구현. 테스트·평가가 이 모듈만 사용한다."""
import re

RULES = [
    ("route", re.compile(r"경로.*교통(정보|요약)")),
    ("nearby", re.compile(r"(주변|근처).*교통(정보|상황|요약|알려)")),
    ("auto", re.compile(r"교통(정보)?요약")),
]


def classify(text: str):
    """route / nearby / auto, 해당 없으면 None."""
    t = re.sub(r"\s+", "", text)
    for mode, rx in RULES:
        if rx.search(t):
            return mode
    return None
