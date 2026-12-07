"""Score blinded system prediction JSONL against gold JSONL, then save a reproducible report.

Predictions are produced by the corresponding system implementation. Each row contains id,
system, seed, initial_provisions, final_provisions, extracted_requirements, predicted_gaps,
decision, full_answer, answer_correct (if reviewer-rated), citations_valid, added_chunks,
llm_calls, runtime_seconds, nli_overlength_pairs. Gold is opened only in this evaluator.
"""
import argparse, json, statistics
from pathlib import Path
from collections import defaultdict
from .metrics import (precision_recall_f1, retrieval_metrics, requirement_coverage,
    sufficiency_metrics, answer_metrics, citation_validity, reviewer_metrics,
    paired_bootstrap, mcnemar_exact, wilson_interval, three_seed_summary)
from .systems import SYSTEMS, SEEDS

def load_jsonl(path):
    with open(path,encoding="utf-8") as f: return [json.loads(x) for x in f if x.strip()]

def gold_label(row):
    return row["scope"]=="in_corpus" and all(r["supporting_provisions"] for r in row["requirements"] if r["mandatory"])

def score(gold_rows,pred_rows):
    gold={r["id"]:r for r in gold_rows if r["split"]=="test"}
    systems=defaultdict(dict)
    for p in pred_rows:
        if p.get("id") in gold and p.get("system") in SYSTEMS: systems[p["system"]][(p["seed"],p["id"])]=p
    output={"systems":{},"comparisons":{},"protocol":{"systems":list(SYSTEMS),"seeds":list(SEEDS),"gold_test_questions":len(gold)}}
    per_system_question={}
    for name, entries in systems.items():
        all_reviewer=[]; citations=[]; costs=[]; retrieval=[]; cov0=[]; covf=[]; sufficient=[]; answer_flags=[]; answer_correct=[]; perq={}; extraction_scores=[]; gap_scores=[]; final_evidence_scores=[]
        for (seed,qid),p in entries.items():
            g=gold[qid]; is_in=g["scope"]=="in_corpus"
            if not is_in: continue
            gold_prov={x for r in g["requirements"] for x in r["supporting_provisions"]}
            retrieval.append(retrieval_metrics(p.get("initial_provisions",[]),gold_prov,5))
            c0=requirement_coverage(g["requirements"],set(p.get("initial_provisions",[])))
            cf=requirement_coverage(g["requirements"],set(p.get("final_provisions",[])))
            cov0.append(c0["coverage"]); covf.append(cf["coverage"]); perq[(seed,qid)]=cf["coverage"]
            final_evidence_scores.append(precision_recall_f1(gold_prov,set(p.get("final_provisions",[]))))
            gold_req={r["id"] for r in g["requirements"]}
            if isinstance(p.get("extracted_gold_requirement_ids"),list):
                extraction_scores.append(precision_recall_f1(gold_req,set(p["extracted_gold_requirement_ids"])))
            if isinstance(p.get("predicted_gap_gold_requirement_ids"),list):
                gold_gaps={r["id"] for r in g["requirements"] if r["mandatory"] and not (set(r["supporting_provisions"]) & set(p.get("initial_provisions",[])))}
                gap_scores.append(precision_recall_f1(gold_gaps,set(p["predicted_gap_gold_requirement_ids"])))
        for seed in SEEDS:
            rows=[(qid,p) for (s,qid),p in entries.items() if s==seed and qid in gold]
            if not rows: continue
            y=[gold_label(gold[qid]) for qid,p in rows]; pred=[p.get("decision")=="SUFFICIENT" for qid,p in rows]
            sufficient.append(sufficiency_metrics(y,pred))
            answer_flags.extend(p.get("decision")=="SUFFICIENT" for qid,p in rows)
            answer_correct.extend(bool(p.get("answer_correct",False)) for qid,p in rows)
            citations.extend(bool(p.get("citations_valid",False)) for qid,p in rows)
            all_reviewer.extend(p["review"] for qid,p in rows if isinstance(p.get("review"),dict))
            costs.extend({k:p.get(k,0) for k in ("added_chunks","llm_calls","runtime_seconds","nli_overlength_pairs")} for qid,p in rows)
        def avg(vals,key): return sum(v[key] for v in vals)/len(vals) if vals else None
        output["systems"][name]={"questions_by_seed":{str(s):sum(1 for key in entries if key[0]==s) for s in SEEDS},
          "initial_retrieval":{k:avg(retrieval,k) for k in ("precision_at_k","recall_at_k","reciprocal_rank")},
          "initial_coverage":sum(cov0)/len(cov0) if cov0 else None,"final_coverage":sum(covf)/len(covf) if covf else None,"coverage_gain":(sum(covf)-sum(cov0))/len(covf) if covf else None,
          "requirement_extraction":{k:avg(extraction_scores,k) for k in ("precision","recall","f1")} if extraction_scores else None,
          "gap_detection":{k:avg(gap_scores,k) for k in ("precision","recall","f1")} if gap_scores else None,
          "final_evidence_provision_scores":{k:avg(final_evidence_scores,k) for k in ("precision","recall","f1")} if final_evidence_scores else None,
          "sufficiency":sufficient,
          "three_seed_sufficiency_mean_plus_minus_sd":({metric:three_seed_summary({seed: [sufficient[i][metric]] for i,seed in enumerate(SEEDS)}) for metric in ("accuracy","false_sufficiency_rate","false_insufficiency_rate")} if len(sufficient)==3 else None),
          "answer_rate_and_selective_accuracy":answer_metrics(answer_flags,answer_correct) if answer_flags else None,
          "citation_validity":citation_validity(citations),"reviewer_ratings_0_to_2":reviewer_metrics(all_reviewer),"cost_means":{k:sum(c[k] for c in costs)/len(costs) if costs else None for k in ("added_chunks","llm_calls","runtime_seconds","nli_overlength_pairs")}}
        per_system_question[name]=perq
    f=per_system_question.get("F",{})
    for label, baseline in (("H1_F_vs_B2_coverage","B2"),("H2_F_vs_B1_coverage","B1"),("H4_F_vs_B4_coverage","B4")):
        common=sorted(set(f)&set(per_system_question.get(baseline,{})))
        if common: output["comparisons"][label]=paired_bootstrap([f[k]-per_system_question[baseline][k] for k in common],seed=2026,samples=10000)
    if "F" in systems and "B3" in systems:
        def correctness(name):
            values={}
            for (seed,qid),p in systems[name].items():
                if qid in gold: values[(seed,qid)]=(p.get("decision")=="SUFFICIENT")==gold_label(gold[qid])
            return values
        a,b=correctness("F"),correctness("B3"); keys=sorted(set(a)&set(b))
        if keys: output["comparisons"]["H3_F_vs_B3"]={"exact_mcnemar_p":mcnemar_exact([a[k] for k in keys],[b[k] for k in keys]),"F_false_sufficiency_wilson":list(wilson_interval(sum((systems["F"][k]["decision"]=="SUFFICIENT") and not gold_label(gold[k[1]]) for k in keys),sum(not gold_label(gold[k[1]]) for k in keys))),"B3_false_sufficiency_wilson":list(wilson_interval(sum((systems["B3"][k]["decision"]=="SUFFICIENT") and not gold_label(gold[k[1]]) for k in keys),sum(not gold_label(gold[k[1]]) for k in keys)))}
    output["protocol"]["missing_systems"] = sorted(set(SYSTEMS)-set(systems))
    output["protocol"]["complete_three_seed_matrix"] = all(name in systems and all(any(seed==s for seed,qid in systems[name]) for s in SEEDS) for name in SYSTEMS)
    output["interpretation"] = "The paper treats H1, H2 and H4 as coverage hypotheses; H3 uses Wilson intervals and exact McNemar. Other comparisons are exploratory and no multiple-testing correction is applied. Missing baselines or seeds mean this report is incomplete, not a completed evaluation."
    return output

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("gold"); ap.add_argument("predictions"); ap.add_argument("--out",default="rag_eval/report.json"); args=ap.parse_args()
    from .validate_annotations import validate_file
    validate_file(args.gold)
    report=score(load_jsonl(args.gold),load_jsonl(args.predictions))
    Path(args.out).write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({"output":args.out,"system_count":len(report["systems"]),"systems_present":list(report["systems"]),"test_questions":report["protocol"]["gold_test_questions"]},indent=2))
if __name__=="__main__": main()
