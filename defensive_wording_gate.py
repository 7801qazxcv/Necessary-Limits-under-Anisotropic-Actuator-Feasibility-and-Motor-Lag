# -*- coding: utf-8 -*-
"""Mechanism-level gate: over-defensive / disclaimer-style writing.

WHY
---
`sci-paper-forge` S10 "去AI腔" and P18 "一条主线 / 不是工作报告", and
`peer-review-response` 6c ("a caveat added at the reviewer's request tends to
end up in four places ... keep the detail in one and a clause in the others")
are prose-only requirements with NO executable FAIL condition. `score.py`
checks only AI_SLOP_WORDS (delve / tapestry / crucial role ...), so a
manuscript carrying 90 negative-qualifier sentences still scores 100/100.
This script turns those three prose rules into a gate that actually fails.

Frozen thresholds (2026-11-25), calibrated on 7 real drafts:
    NARROW disclaimer lexicon: current manuscript 26 sentences / 0.123 share;
    every other real draft <= 2 / <= 0.042  ->  FAIL at >8 or >0.08.
    BROAD negation (90 / 0.450 on this manuscript) is reported as a diagnostic
    but NEVER used for FAIL: it false-positives on ordinary scientific prose.
Thresholds leave room for mandatory material (Limitations, AI-use disclosure,
Data availability, theorem scope conditions, competing-interests statement).

RATCHET: after a PASS, later runs may not exceed the passed values. This
counters the one-way ratchet in which every review round ADDS a caveat and
no round removes one.

VALIDATION (peer-review-response/references/gate-validation-method.md):
    1 synthetic bidirectional (good -> 0, bad -> 1)
    2 real-draft PASS check on other projects (no false positives)
    3 real-draft defect check (current draft FAILs; bad synthetic still FAILs)
    4 mixed-language zh+en check
`--self-test` runs 1 + 4; `--pdf` / `--text` run on real drafts.
Run it from the project root (cwd), so one copy works for every project.

Usage:
    python defensive_wording_gate.py                  # strict; exit 1 on FAIL
    python defensive_wording_gate.py --report        # report only; exit 0
    python defensive_wording_gate.py --self-test     # bidirectional + zh/en
    python defensive_wording_gate.py --pdf PATH      # another PDF
    python defensive_wording_gate.py --text PATH     # .tex / .md / .txt
"""
import os, re, sys, json

HERE = os.path.dirname(os.path.abspath(__file__))
# Portable: resolve the manuscript from the CALLER's working directory, not
# from this file's location. The same bytes live both in the skill's scripts/
# dir and in each project root; a HERE-based default breaks the skill copy.
CWD = os.getcwd()
PDF = os.path.join(CWD, "paper", "main.pdf")
OUT = os.path.join(CWD, "defensive_wording_gate.json")
STATE = os.path.join(CWD, "defensive_wording_gate-state.json")

# Calibrated 2026-11-25 on 7 real drafts (probe_gate_calibration.py).
# NARROW disclaimer lexicon: current manuscript 26 / 0.123; every other real
# draft <= 2 / <= 0.042. Thresholds leave room for mandatory boundary prose.
MAX_NEG_SENTENCES = 8
MAX_NEG_SHARE = 0.08
BASELINE = {"broad_negative_sentences": 90, "broad_share": 0.450,
            "disclaimer_sentences": 26, "disclaimer_share": 0.123}

# BROAD negation is DIAGNOSTIC ONLY. Scientific prose legitimately contains
# "no significant detection" / "not constrained" / "only weakly"; counting
# those as disclaimers false-positives on real drafts (measured: a real ApJ
# draft scored 137 / 27.5% under this lexicon). Never use it for FAIL.
NEG_BROAD = re.compile(
    r"\b(not|no|neither|never|do not|does not|is not|are not|cannot|only|"
    r"rather than|without|not claimed|not a reproduction)\b", re.I)

# NARROW = the disclaimer-style wording the user actually flagged.
NEG_EN = re.compile(
    r"\b(we do not|we did not|we cannot|we make no|do not claim|does not claim|"
    r"not claimed|no claim|is not claimed|are not claimed|not a reproduction|"
    r"not a demonstration|not intended to|should not be (?:read|taken|interpreted) as|"
    r"not (?:transcribed|re-tuned|cherry)|added after the frozen|"
    r"excluded from all statistics|no hardware|simulation only|purely numerical|"
    r"not established|does not replicate|do not replicate|is not a reproduction|"
    r"rather than transcribed|regenerated or re-verified|without claiming)\b", re.I)
# Deliberately narrow: ordinary technical terms such as 非线性 / 非对称 / 无限
# must NOT be counted. Only disclaimer-style Chinese negations are matched.
NEG_ZH = re.compile(
    r"(不主张|不声称|并未|并不|尚未|尚不|没有|无法|不得|不予|"
    r"未(?:进行|开展|执行|验证|测试|能)|无(?:硬件|实测)|我们不|本文不|"
    r"免责声明|不构成|不等同于|不能证明)")


def units(s):
    """Length in 'word units': latin words + CJK chars / 2."""
    return len(re.findall(r"[A-Za-z0-9']+", s)) + \
           len(re.findall(r"[\u4e00-\u9fff]", s)) / 2.0


def is_fragment(s):
    """Table / equation / macro residue rendered into the PDF text layer."""
    return any(c in s for c in ("\\", "$", "&"))


_ENVS = r"table|tabular|figure|equation|align|gather|theorem|proof|thebibliography|itemize|enumerate"


def clean_tex(text):
    """Strip LaTeX structure before scanning.

    gate-validation-method.md: 'strip theorem/proof/figure/table/equation/align
    environments + inline math BEFORE scanning'. Without this, every prose line
    containing \\cite{...} is discarded as a fragment and the gate passes
    vacuously (observed: a real draft reduced to 0 sentences).
    """
    t = re.sub(r"(?m)%.*$", "", text)                              # comments
    t = re.sub(r"\\(?:begin|end)\{(?:%s)\*?\}" % _ENVS, " ", t)
    t = re.sub(r"\\(?:begin|end)\{[^}]*\}", " ", t)
    t = re.sub(r"\$[^$]*\$", " ", t)                               # inline math
    t = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?\{([^}]*)\}", r"\1", t)  # cmd{arg} -> arg
    t = re.sub(r"\\[a-zA-Z]+\*?", " ", t)
    t = re.sub(r"[{}&]", " ", t)
    return t


def analyse(text):
    t = re.sub(r"\s+", " ", text).strip()
    # References / bibliography are citation text, not the manuscript's prose
    # voice; they are dense in 'no / not / non-' and would inflate the count.
    rm = re.search(r"\b(?:References|Bibliography|REFERENCES|参考文献)\b", t)
    if rm and rm.start() > 0.30 * len(t):
        t = t[:rm.start()]
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？；])", t)
    sents = []
    for s in parts:
        s = s.strip()
        u = units(s)
        # >60 units is a table row / multi-column block / equation residue,
        # NOT a prose sentence (real measured residues: 164 and 319 units).
        # Counting them as 'long disclaimers' is the false-positive mode the
        # gate-validation skill explicitly warns about.
        if u < 8 or u > 60 or is_fragment(s):
            continue
        if len(re.findall(r"\d", s)) > 0.25 * max(1, len(s)):
            continue
        sents.append(s)
    neg = [s for s in sents if NEG_EN.search(s) or NEG_ZH.search(s)]
    broad = [s for s in sents if NEG_BROAD.search(s) or NEG_ZH.search(s)]
    lens = [units(s) for s in neg]
    total_u = units(t) or 1.0
    return {
        "units": round(total_u, 1),
        "sentences": len(sents),
        "negative_sentences": len(neg),
        "broad_negative_sentences": len(broad),
        "broad_negative_share": round(sum(units(s) for s in broad) / total_u, 4),
        "negative_zh_sentences": sum(1 for s in neg if NEG_ZH.search(s)),
        "negative_units": round(sum(lens), 1),
        "negative_word_share": round(sum(lens) / total_u, 4),
        "max_negative_sentence_units": round(max(lens), 1) if lens else 0,
        "long_examples": [s[:220] for s in sorted(neg, key=lambda x: -units(x))[:8]],
    }


def check(m, state):
    f = []
    if m["negative_sentences"] > MAX_NEG_SENTENCES:
        f.append("negative_sentences %d > %d" % (m["negative_sentences"], MAX_NEG_SENTENCES))
    if m["negative_word_share"] > MAX_NEG_SHARE:
        f.append("negative_word_share %.3f > %.2f" % (m["negative_word_share"], MAX_NEG_SHARE))
    lp = (state or {}).get("last_pass")
    if lp:
        if m["negative_sentences"] > lp["negative_sentences"]:
            f.append("ratchet: negative_sentences rose above last PASS (%d)" %
                     lp["negative_sentences"])
        if m["negative_word_share"] > lp["negative_word_share"] + 1e-6:
            f.append("ratchet: negative_word_share rose above last PASS (%.3f)" %
                     lp["negative_word_share"])
    return f


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


GOOD_EN = (
    "We derive a controller-independent necessary bound on the recoverable angular "
    "impulse within the principal-axis trajectory class. The bound follows from the "
    "actuator feasibility constraint and the rotor time constant, and holds for every "
    "admissible control sequence in that class. We construct a certified sufficient "
    "boundary by optimising a quadratic Lyapunov proxy over the same scenario grid. "
    "Comparing the two bounds across four disturbance directions and three motor-lag "
    "families yields a three-way decomposition of the impulse axis into certified, "
    "observed and unresolved regions. The gap between the bounds measures controller "
    "suboptimality together with the axis-coupling term. A single identified platform "
    "reproduces the zero-violation count and preserves the ordering of the axis-wise "
    "necessary bounds. The reproduction package regenerates every displayed number "
    "from the on-disk result artifacts and records the provenance of each parameter. "
    "We report the anisotropy advantage, its sensitivity to the calibration grid, and "
    "the failure boundary on the identified platform. Section four states the theorem "
    "and proves it under the stated trajectory class restriction. Section five "
    "describes the computational evaluation and the reconciliation between theory and "
    "observation. These results characterise where recovery ceases to be feasible, "
    "independent of any particular controller design. The accompanying figures show "
    "the boundary search and the diagnostic sweep across all four directions. "
    "Limitations. The study is analytical and computational; no hardware flight test "
    "was performed. The identified-platform configuration does not reproduce the "
    "anisotropy advantage. The necessary bound is stated within the A1 trajectory "
    "class; extending it requires an explicit bound on the gyroscopic term. Point "
    "estimates are conditional on the fixed scenario grid."
)
BAD_EN = " ".join(
    "We do not claim that result %d is new or experimentally validated." % i
    for i in range(35))
GOOD_ZH = (
    "本文在主轴轨迹类内给出了控制器无关的不可恢复角冲量必要上界。"
    "该上界由执行器可行性约束与转子时间常数导出，对该轨迹类内任意容许控制序列成立。"
    "我们进一步用二次 Lyapunov 代理构造可证充分边界，并在四个扰动方向与三类电机滞后族上比较两者。"
    "比较结果把冲量轴分解为已认证、已观测与未判定三个区域，其间距刻画了控制器次优性与轴向耦合项。"
    "单一辨识机型复现了零违规计数，并保持各轴必要上界的排序。"
    "复现包从磁盘结果文件重新生成每一个显示数字，并记录每个参数的来源。"
    "局限。本研究为解析与计算研究，未进行硬件飞行试验；辨识机型配置未复现各向异性优势。"
    "必要上界仅在 A1 轨迹类内陈述，推广它需要给出陀螺项的显式界。"
)
BAD_ZH = "".join(
    "本文不主张结果%d具有普适性，亦未进行硬件验证，并不构成工程结论。" % i
    for i in range(35))


def self_test():
    cases = [("good-en (PASS)", GOOD_EN, False),
             ("bad-en  (FAIL)", BAD_EN, True),
             ("good-zh (PASS)", GOOD_ZH, False),
             ("bad-zh  (FAIL)", BAD_ZH, True)]
    ok = True
    print("=== self-test: bidirectional + mixed-language ===")
    for name, text, expect_fail in cases:
        m = analyse(text)
        f = check(m, {})
        got_fail = bool(f)
        mark = "OK" if got_fail == expect_fail else "WRONG"
        if mark == "WRONG":
            ok = False
        print("  %-16s neg=%2d share=%.3f zh=%2d -> %-4s [%s]" %
              (name, m["negative_sentences"], m["negative_word_share"],
               m["negative_zh_sentences"], "FAIL" if got_fail else "PASS", mark))
    print("  SELF-TEST:", "PASS" if ok else "FAILED")
    return 0 if ok else 2


def main():
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    report_only = "--report" in args
    src = PDF
    mode = "pdf"
    if "--pdf" in args:
        src, mode = args[args.index("--pdf") + 1], "pdf"
    elif "--text" in args:
        src, mode = args[args.index("--text") + 1], "text"

    text, how = None, "unavailable"
    if mode == "pdf":
        try:
            import fitz
            d = fitz.open(src)
            text = " ".join(p.get_text() for p in d)
            how = "pdf-fitz"
        except Exception as e:
            how = "unavailable:%s" % type(e).__name__
    else:
        try:
            text = clean_tex(open(src, encoding="utf-8", errors="ignore").read())
            how = "text-file(cleaned)"
        except Exception as e:
            how = "unavailable:%s" % type(e).__name__

    if not text or not text.strip():
        # Silence is NOT a pass. peer-review-response: "silence is not the gate".
        print("GATE ERROR: cannot read manuscript text (%s); refusing to pass" % how)
        return 2

    m = analyse(text)
    state = load_state()
    f = check(m, state)
    rec = {
        "source": os.path.relpath(src, HERE).replace("\\", "/") if src.startswith(CWD) else src,
        "extractor": how,
        "baseline": BASELINE,
        "thresholds": {"max_disclaimer_sentences": MAX_NEG_SENTENCES,
                       "max_disclaimer_word_share": MAX_NEG_SHARE,
                       "lexicon": "narrow (broad negation is diagnostic only)",
                       "ratchet_vs_last_pass": True},
        "metrics": m,
        "failures": f,
        "verdict": "PASS" if not f else "FAIL",
        "mode": "report" if report_only else "strict",
    }
    json.dump(rec, open(OUT, "w", encoding="utf-8", newline="\n"),
              ensure_ascii=False, indent=2)
    print("=== defensive_wording_gate ===")
    print("  source:", rec["source"], "| extractor:", how)
    print("  units=%.1f sentences=%d negative=%d (zh=%d) share=%.3f longest=%.1f" %
          (m["units"], m["sentences"], m["negative_sentences"],
           m["negative_zh_sentences"], m["negative_word_share"],
           m["max_negative_sentence_units"]))
    print("  broad-negation diagnostic: %d sentences / %.3f share (NOT a FAIL criterion)" %
          (m["broad_negative_sentences"], m["broad_negative_share"]))
    print("  baseline 2026-11-25: 26 disclaimer sentences / 0.123 share (narrow lexicon)")
    print("  thresholds: <=%d disclaimer sentences / <=%.2f share + ratchet" %
          (MAX_NEG_SENTENCES, MAX_NEG_SHARE))
    for x in f:
        print("  FAIL:", x)
    print("  VERDICT:", rec["verdict"], "| written:", os.path.basename(OUT))
    if not f and not report_only:
        state["last_pass"] = {"negative_sentences": m["negative_sentences"],
                             "negative_word_share": m["negative_word_share"]}
        json.dump(state, open(STATE, "w", encoding="utf-8", newline="\n"),
                  ensure_ascii=False, indent=2)
    if report_only:
        return 0
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main())
