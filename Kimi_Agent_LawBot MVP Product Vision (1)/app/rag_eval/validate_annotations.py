"""Strict JSONL gold annotation validation. Gold files are never imported by rag_service."""
import json
import re
import sys
from collections import Counter

PROVISION = re.compile(r"^(BNS|BNSS):[A-Za-z0-9().-]+$")

def validate_record(row: dict) -> list[str]:
    issues = []
    if not isinstance(row, dict): return ["record must be a JSON object"]
    if not isinstance(row.get("id"), str) or not row["id"].strip(): issues.append("id is required")
    if row.get("split") not in {"development", "test"}: issues.append("split must be development or test")
    if row.get("scope") not in {"in_corpus", "out_of_corpus"}: issues.append("scope must be in_corpus or out_of_corpus")
    subtype=row.get("out_of_corpus_type")
    if row.get("scope")=="out_of_corpus" and subtype not in {"fully", "partially"}: issues.append("out_of_corpus_type must be fully or partially for out-of-corpus questions")
    if row.get("scope")=="in_corpus" and subtype is not None: issues.append("out_of_corpus_type is only valid for out_of_corpus questions")
    if not isinstance(row.get("question"), str) or not row["question"].strip(): issues.append("question is required")
    requirements = row.get("requirements")
    if not isinstance(requirements, list) or not requirements:
        issues.append("requirements must be a non-empty list"); return issues
    if len(requirements) > 5: issues.append("at most five requirements are supported")
    ids = set(); has_mandatory = False
    for i, req in enumerate(requirements):
        prefix = f"requirements[{i}]"
        if not isinstance(req, dict): issues.append(f"{prefix} must be an object"); continue
        if not isinstance(req.get("id"), str) or not req["id"].strip(): issues.append(f"{prefix}.id is required")
        elif req["id"] in ids: issues.append(f"duplicate requirement id {req['id']}")
        else: ids.add(req["id"] )
        if not isinstance(req.get("description"), str) or not req["description"].strip(): issues.append(f"{prefix}.description is required")
        if not isinstance(req.get("mandatory"), bool): issues.append(f"{prefix}.mandatory must be boolean")
        else: has_mandatory |= req["mandatory"]
        support = req.get("supporting_provisions")
        if not isinstance(support, list) or any(not isinstance(x, str) or not PROVISION.fullmatch(x) for x in support): issues.append(f"{prefix}.supporting_provisions must contain provision IDs like BNS:103")
        elif len(set(support)) != len(support): issues.append(f"{prefix}.supporting_provisions must be unique")
    if not has_mandatory: issues.append("at least one requirement must be mandatory")
    mandatory_rows=[r for r in requirements if isinstance(r,dict) and r.get("mandatory") is True]
    if row.get("scope") == "in_corpus" and mandatory_rows and any(not r.get("supporting_provisions") for r in mandatory_rows): issues.append("every mandatory in_corpus requirement needs a gold support provision")
    if row.get("scope") == "out_of_corpus" and subtype == "fully" and any(r.get("supporting_provisions") for r in mandatory_rows): issues.append("fully out-of-corpus questions cannot have in-corpus support for mandatory requirements")
    if row.get("scope") == "out_of_corpus" and subtype == "partially" and (not any(r.get("supporting_provisions") for r in mandatory_rows) or not any(not r.get("supporting_provisions") for r in mandatory_rows)):
        issues.append("partially out-of-corpus questions need both supported and unsupported mandatory requirements")
    return issues

def validate_file(path: str, minimum: int = 50, target: int = 100) -> dict:
    rows=[]; seen=set()
    with open(path, encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip(): continue
            try: row=json.loads(line)
            except json.JSONDecodeError as exc: raise ValueError(f"line {line_number}: invalid JSON: {exc}") from exc
            issues=validate_record(row)
            rid=row.get("id") if isinstance(row,dict) else None
            if rid in seen: issues.append("duplicate id")
            seen.add(rid)
            if issues: raise ValueError(f"line {line_number}: "+"; ".join(issues))
            rows.append(row)
    if len(rows)<minimum: raise ValueError(f"need at least {minimum} reviewer-annotated questions; found {len(rows)}")
    splits=Counter(r["split"] for r in rows)
    valid_target = len(rows) == target and splits["development"] == 20 and splits["test"] == 80
    valid_pilot = len(rows) >= minimum and splits["development"] == 10 and splits["test"] == len(rows)-10 and splits["test"] >= 40
    if not (valid_target or valid_pilot):
        raise ValueError(f"protocol requires either 100 questions (20 development/80 test) or a pilot of at least 50 (10 development/at least 40 test); got {splits}")
    return {"total":len(rows),"development":splits["development"],"test":splits["test"],"scope_counts":dict(Counter(r["scope"] for r in rows)),"limitation":None if len(rows)>=target else f"pilot dataset: {len(rows)} questions (paper target {target})"}

if __name__ == "__main__":
    try: print(json.dumps(validate_file(sys.argv[1]), indent=2))
    except Exception as exc: print(str(exc), file=sys.stderr); raise SystemExit(1)
