"""Standard-library metrics for the research questions and reported hypotheses."""
from __future__ import annotations
import math
import random

def precision_recall_f1(relevant: set, predicted: set, denominator: int | None = None) -> dict:
    precision = len(relevant & predicted) / denominator if denominator else (len(relevant & predicted) / len(predicted) if predicted else 0.0)
    recall = len(relevant & predicted) / len(relevant) if relevant else 0.0
    return {"precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}

def retrieval_metrics(ranked_provisions: list[str], gold_provisions: set[str], k: int = 5) -> dict:
    first_k = ranked_provisions[:k]
    return {
        "precision_at_k": sum(provision in gold_provisions for provision in first_k) / k,
        "recall_at_k": len(set(first_k) & gold_provisions) / len(gold_provisions) if gold_provisions else 0.0,
        "reciprocal_rank": next((1 / rank for rank, provision in enumerate(ranked_provisions, 1) if provision in gold_provisions), 0.0),
    }

def requirement_coverage(requirements: list[dict], evidence_provisions: set[str]) -> dict:
    mandatory = [r for r in requirements if r.get("mandatory", True)]
    covered = sum(bool(set(r.get("supporting_provisions", [])) & evidence_provisions) for r in mandatory)
    return {"covered": covered, "total": len(mandatory), "coverage": covered / len(mandatory) if mandatory else 0.0}

def sufficiency_metrics(gold_sufficient: list[bool], predicted_sufficient: list[bool]) -> dict:
    if len(gold_sufficient) != len(predicted_sufficient) or not gold_sufficient:
        raise ValueError("gold and predicted labels must have equal non-zero lengths")
    tp = sum(g and p for g, p in zip(gold_sufficient, predicted_sufficient))
    tn = sum(not g and not p for g, p in zip(gold_sufficient, predicted_sufficient))
    fp = sum(not g and p for g, p in zip(gold_sufficient, predicted_sufficient))
    fn = sum(g and not p for g, p in zip(gold_sufficient, predicted_sufficient))
    total = len(gold_sufficient)
    return {"tp": tp, "tn": tn, "fp": fp, "fn": fn, "accuracy": (tp + tn) / total,
            "false_sufficiency_rate": fp / (fp + tn) if fp + tn else 0.0,
            "false_insufficiency_rate": fn / (fn + tp) if fn + tp else 0.0,
            **precision_recall_f1({i for i, x in enumerate(gold_sufficient) if x}, {i for i, x in enumerate(predicted_sufficient) if x})}

def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, center - radius), min(1.0, center + radius)

def paired_bootstrap(differences: list[float], seed: int = 2026, samples: int = 10_000) -> tuple[float, float, float]:
    if not differences:
        raise ValueError("differences cannot be empty")
    rng = random.Random(seed)
    n = len(differences)
    means = sorted(sum(differences[rng.randrange(n)] for _ in range(n)) / n for _ in range(samples))
    return sum(differences) / n, means[int(0.025 * samples)], means[min(samples - 1, int(0.975 * samples))]

def mcnemar_exact(first_correct: list[bool], second_correct: list[bool]) -> float:
    if len(first_correct) != len(second_correct):
        raise ValueError("paired correctness arrays must have the same length")
    first_only = sum(a and not b for a, b in zip(first_correct, second_correct))
    second_only = sum(not a and b for a, b in zip(first_correct, second_correct))
    discordant = first_only + second_only
    if not discordant:
        return 1.0
    tail = sum(math.comb(discordant, i) for i in range(min(first_only, second_only) + 1)) / (2 ** discordant)
    return min(1.0, 2 * tail)

def select_nli_threshold(probabilities: list[float], verified_labels: list[bool], seed: int = 2026) -> tuple[float, dict[float, float]]:
    """Choose mean-F1 τ on development folds only; higher τ wins a tie."""
    if len(probabilities) != len(verified_labels) or len(probabilities) < 5:
        raise ValueError("five-fold threshold selection needs at least five paired development labels")
    if any(p < 0 or p > 1 for p in probabilities):
        raise ValueError("NLI probabilities must be in [0, 1]")
    rng = random.Random(seed)
    indices = list(range(len(probabilities)))
    rng.shuffle(indices)
    folds = [indices[offset::5] for offset in range(5)]
    candidates = (0.5, 0.7, 0.8, 0.9)
    scores = {}
    for threshold in candidates:
        fold_scores = []
        for fold in folds:
            predicted = {i for i in fold if probabilities[i] >= threshold}
            relevant = {i for i in fold if verified_labels[i]}
            fold_scores.append(precision_recall_f1(relevant, predicted)["f1"])
        scores[threshold] = sum(fold_scores) / len(fold_scores)
    selected = max(candidates, key=lambda threshold: (scores[threshold], threshold))
    return selected, scores


def gap_detection_metrics(gold_gaps: set, predicted_gaps: set) -> dict:
    return precision_recall_f1(gold_gaps, predicted_gaps)

def answer_metrics(decisions: list[bool], correctness: list[bool]) -> dict:
    if len(decisions) != len(correctness) or not decisions:
        raise ValueError("decisions and correctness must have equal non-zero lengths")
    answered = sum(decisions)
    correct_answered = sum(d and c for d,c in zip(decisions,correctness))
    return {"answer_rate": answered/len(decisions), "selective_accuracy": correct_answered/answered if answered else 0.0,
            "answered": answered, "correct_answered": correct_answered}

def citation_validity(valid: list[bool]) -> dict:
    if not valid: return {"validity": 0.0, "valid": 0, "total": 0, "wilson_95": [0.0, 0.0]}
    successes=sum(valid)
    return {"validity": successes/len(valid), "valid": successes, "total": len(valid), "wilson_95": list(wilson_interval(successes,len(valid)))}

def reviewer_metrics(reviews: list[dict]) -> dict:
    """Summarize independently supplied 0-2 legal-reviewer ratings; never fabricate them."""
    dimensions=("correctness","completeness","faithfulness")
    result={}
    for dim in dimensions:
        vals=[float(r[dim]) for r in reviews if isinstance(r.get(dim),(int,float)) and 0 <= r[dim] <= 2]
        result[dim]={"mean":sum(vals)/len(vals) if vals else None,"n":len(vals)}
    return result

def three_seed_summary(seed_results: dict[int, list[float]]) -> dict:
    if len(seed_results)!=3: raise ValueError("paper protocol requires exactly three seed runs")
    lengths={len(v) for v in seed_results.values()}
    if len(lengths)!=1 or not next(iter(lengths)): raise ValueError("seed runs must contain aligned non-empty question metrics")
    values=list(seed_results.values()); n=len(values[0]); means=[]; stds=[]
    for i in range(n):
        xs=[float(seed[i]) for seed in values]; mean=sum(xs)/3
        means.append(mean); stds.append(math.sqrt(sum((x-mean)**2 for x in xs)/2))
    return {"mean":means,"sample_std":stds,"seeds":sorted(seed_results)}

def compare_paired(first: list[float], second: list[float], seed: int=2026) -> dict:
    if len(first)!=len(second) or not first: raise ValueError("paired system scores must be aligned and non-empty")
    estimate,low,high=paired_bootstrap([b-a for a,b in zip(first,second)],seed=seed,samples=10_000)
    return {"mean_difference":estimate,"bootstrap_95":[low,high],"samples":10_000}
