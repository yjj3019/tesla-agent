#!/usr/bin/env python3
"""로컬 평가: 구조 검증, 트리거 정확도, 응답 규격 검사, 브리핑 엔진 시나리오. 실패 시 exit 1.
LLM 실행이 필요한 evals.json assertion은 수동 평가 대상이다(TEST_LOG.md)."""
import json
import sys
from pathlib import Path

import check_response
import engine
import engine_test
import triggers
import validate

D = Path(__file__).parent


def jsonl(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> int:
    fails = 0
    print("== 구조 검증")
    errs = validate.run()
    for e in errs:
        print("  FAIL", e)
    fails += len(errs)

    print("== 트리거 (dataset.jsonl + triggers.json)")
    cases = [(r["input"], None if r["intent"] == "none" else r["intent"])
             for r in jsonl(D / "evals/dataset.jsonl")]
    for c in json.loads((D / "evals/triggers.json").read_text(encoding="utf-8"))["test_cases"]:
        cases.append((c["input"], "any" if c["should_trigger"] else None))
    bad = 0
    for text, want in cases:
        got = triggers.classify(text)
        ok = (got is None) if want is None else (got is not None if want == "any" else got == want)
        if not ok:
            bad += 1
            print(f"  FAIL {text!r}: expect={want} got={got}")
    print(f"  {len(cases) - bad}/{len(cases)} 통과")
    fails += bad

    print("== 응답 규격 (responses.jsonl)")
    rs = jsonl(D / "evals/responses.jsonl")
    bad = 0
    for r in rs:
        if r.get("kind") == "evidence":
            errs = check_response.check_evidence(r["text"], r.get("proposal"))
        elif r.get("kind") == "followup":
            errs = check_response.check_followup(r["text"])
        elif r.get("kind") == "core":
            errs = check_response.check_core(r["text"])
        elif r.get("kind") == "screen":      # 화면 답변은 그때의 도구 결과(fixture)와 맞춰 본다
            b = json.loads((D / f"evals/fixtures/{r['fixture']}.json").read_text(encoding="utf-8"))["bundle"]
            errs = check_response.check_screen(r["text"], engine.brief({**b, "core": r.get("core", False)})["decisions"])
        else:
            errs = check_response.check(r["text"], r["mode"])
        if bool(errs) == r["valid"]:
            bad += 1
            print(f"  FAIL {r['text'][:40]!r}: valid={r['valid']} errs={errs}")
    print(f"  {len(rs) - bad}/{len(rs)} 통과")
    fails += bad

    print("== 브리핑 엔진 (engine_test.py, evals/fixtures)")
    errs, n = engine_test.run()
    for e in errs:
        print("  FAIL", e)
    print(f"  시나리오 {n}개, 실패 {len(errs)}")
    fails += len(errs)

    print("== 실차/LLM 평가: evals.json·TEST_LOG.md (수동)")
    print("PASS" if not fails else f"FAIL ({fails})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
