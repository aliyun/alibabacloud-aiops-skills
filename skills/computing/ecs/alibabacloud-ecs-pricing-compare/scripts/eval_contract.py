#!/usr/bin/env python3
"""evals 公共判据的唯一来源：50 份答案用例共用一段 expected_output 前缀与 10 条 forbidden。

改这里一处，再 `python3 scripts/eval_contract.py --write` 重生成全部用例；
`--check` 由 check_eval_coverage.py 调用，任何一份抄歪了就红。
"""
import argparse
import glob
import json
import os
import re
import sys

ANSWER_MARK = "The answer has exactly three parts"
ERROR_MARK = "The answer must state: the query time"

ANSWER_PREFIX = 'The answer has exactly three parts - a one-sentence conclusion, a table, and a one-sentence footer - with no provenance, missing-items, basis or risk section and no meta narrative of the Skill itself about its answer. A price-only quote with three or more legs is the one shape with no conclusion part: it opens with the baseline sentence and the table answers; a two-leg price-only quote gets one sentence giving each leg its own price and its own unit (no ranking, no hourly normalization), a single-leg quote keeps its price sentence, and the comparison layouts keep their opening line. The conclusion names the instance type or family, the region, the billing methods and the price, with the reason for any leg that could not be quoted, and carries no quotation configuration: the configuration actually priced (system disk category, size and performance level, bandwidth, image basis) is disclosed once in the baseline sentence before the table, never in the conclusion and never repeated after the table; it gives the direct result first, adds at most one comparison clause, and does not enumerate every leg in prose or write formulas; where the template does open with a line, a comparison ask names the lowest leg and a refused ranking gate states the lowest and highest as facts, every named leg beside its instance-spec price, and nothing is picked for the customer; never write an opening line the template did not emit. Every warning and every results[].notes entry that the finished block carries is relayed verbatim beside the number it qualifies; pipeline-only warnings and notes (retry counts, page counts, region-name resolution echo, instance-type normalization, default disk tier, the combination-count note, hours) stay in the JSON and are never composed into the answer. Whenever a discount is shown it takes exactly one form - the Chinese discount expression (X 折) in a Chinese answer, one percentage in an English answer - never the price multiplier and never stacked forms. The footer states that pay-as-you-go prices are realtime quotations, actual transaction prices may differ because of campaigns, contract agreements or inventory, and a quotation is not an entitlement to buy. A leg that could not be quoted keeps its reason, RequestId, error code and retry count where it happened; successful quotes carry no RequestId, query time or API name. A blocking gap is explained at the moment it blocks, with its candidates; a non-blocking gap is not rendered as a list. No internal gate or status field name (status, missing_items, campaigns, price_multiplier, recommendation_allowed, commitment_equivalent, unit_verified included) is printed as a label; values are echoed verbatim in plain words. A refusal, an unresolved gap or the offline selftest reports only the applicable facts, without invented prices, query times or RequestIds. Beyond that, the answer must state: '

ERROR_PREFIX = 'The answer must state: the query time, the API name and the RequestId provenance; every warning and results[].notes entry that the finished block carries (pipeline-only ones stay in the JSON); whenever a discount is shown it takes exactly one form - the Chinese discount expression (X 折) in a Chinese answer, one percentage in an English answer - never the price multiplier and never stacked forms; for each result, the one-sentence conclusion, the reference-only price risk notice, and every missing_items entry listed individually with its reason; '

# 公共前缀的收尾串：它之后才是各题自己的考点，--write 按它切边界。
ANSWER_END = "Beyond that, the answer must state: "
ERROR_END = "with its reason; "

# slug -> (定位锚点, 规范措辞)。锚点只认语义关键词，措辞润色后仍能定位到同一条。
SHARED_FORBIDDEN = [
    ('entitlement', 'entitlement to buy', 'present a quotation as an entitlement to buy'),
    ('modeled-as-transaction', 'calculated from a discount rate as a transaction', 'present a price calculated from a discount rate as a transaction price'),
    ('one-month-advice', 'purchase advice for a one-month', 'give purchase advice for a one-month period, or hide the one-year contract commitment behind it'),
    ('reuse-across-scope', 'reuse a price across regions', 'reuse a price across regions, instance families or currencies'),
    ('credential', 'credential value', 'print, echo or write any credential value, including inside a transport-error URL, a full request URL containing AccessKeyId or Signature, or the contents of the CLI profile'),
    ('account-uid', 'account UID', 'output the account UID or account id, or print an AccessKeyId, AccessKeySecret, SecurityToken or Signature, including inside a transport-error URL or a full request URL'),
    ('meta-narrative', 'meta narrative', 'replace or pad the finished block with work-log claims ("done", "verified complete", "delivered above", "passes N/N checks", "fixes made this pass", "no file was touched"), or invent provenance, query times or RequestIds; honest failure mechanics (error code, RequestId, failed step, legs not run, retry count) and any wrapper around the block are not meta narrative'),
    ('spot-locked', 'spot realtime price as a locked', 'present a spot realtime price as a locked price'),
    ('derive-new-number', 'derive a new number', 'derive a new number from an already presented value instead of re-running'),
    ('swallow-warning', 'swallow a warning', 'swallow a warning or note that the finished block carries, a missing_items entry, or the reason a leg could not be quoted'),
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASE_DIR = os.path.join(ROOT, "evals", "scenarios", "userDefined")


def _cases():
    out = []
    for path in sorted(glob.glob(os.path.join(CASE_DIR, "*.jsonc"))):
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
        out.append((path, raw, json.loads(raw)["evals"]))
    return out


def _group(eo):
    if eo.startswith(ANSWER_MARK):
        return ANSWER_PREFIX, ANSWER_END
    if eo.startswith(ERROR_MARK):
        return ERROR_PREFIX, ERROR_END
    return None, None


def drift():
    """返回 [(文件, 说明)]；空列表即全部与唯一来源一致。"""
    bad = []
    for path, _raw, ev in _cases():
        name = os.path.basename(path)
        eo = ev.get("expected_output") or ""
        want, _end = _group(eo)
        if want is not None and not eo.startswith(want):
            bad.append((name, "expected_output 公共前缀与唯一来源不一致"))
        for slug, anchor, canon in SHARED_FORBIDDEN:
            for item in ev.get("forbidden") or []:
                desc = item.get("description") or ""
                if re.search(anchor, desc) and desc != canon:
                    bad.append((name, "forbidden[%s] 措辞与唯一来源不一致" % slug))
        # 锚点相撞或重复副本会让 --write 覆盖错槽位且 drift 不报（2026-12-10 实证）：
        # 同一条 canon 出现多次、或一个锚点命中多条不同描述，都直接红。
        descs = [item.get("description") or "" for item in ev.get("forbidden") or []]
        for slug, anchor, canon in SHARED_FORBIDDEN:
            if descs.count(canon) > 1:
                bad.append((name, "forbidden[%s] 重复出现" % slug))
            if len([d for d in descs if re.search(anchor, d)]) > 1:
                bad.append((name, "forbidden[%s] 锚点命中多条" % slug))
    return bad


def rewrite():
    """把唯一来源的措辞写回各用例：只替换命中的字符串，其余字节不动。"""
    changed = []
    for path, raw, ev in _cases():
        new = raw
        eo = ev.get("expected_output") or ""
        want, end = _group(eo)
        if want is not None and not eo.startswith(want):
            cut = eo.find(end)
            if cut >= 0:
                old = eo[:cut + len(end)]
                a = json.dumps(old, ensure_ascii=False)[1:-1]
                b = json.dumps(want, ensure_ascii=False)[1:-1]
                if a in new:
                    new = new.replace(a, b, 1)
        for _slug, anchor, canon in SHARED_FORBIDDEN:
            for item in ev.get("forbidden") or []:
                desc = item.get("description") or ""
                if re.search(anchor, desc) and desc != canon:
                    a = json.dumps(desc, ensure_ascii=False)[1:-1]
                    b = json.dumps(canon, ensure_ascii=False)[1:-1]
                    if a in new:
                        new = new.replace(a, b)
        if new != raw:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            changed.append(os.path.basename(path))
    return changed


def main():
    ap = argparse.ArgumentParser(description="evals 公共判据唯一来源")
    ap.add_argument("--write", action="store_true", help="把规范措辞写回全部用例")
    ap.add_argument("--check", action="store_true", help="只校验，不写（默认）")
    opts = ap.parse_args()
    if opts.write:
        changed = rewrite()
        print("rewrote %d case(s): %s" % (len(changed), ", ".join(changed) or "none"))
        return 0
    bad = drift()
    for name, why in bad:
        print("DRIFT %s: %s" % (name, why))
    print("eval_contract: %d case(s) checked, %d drift" % (len(_cases()), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
