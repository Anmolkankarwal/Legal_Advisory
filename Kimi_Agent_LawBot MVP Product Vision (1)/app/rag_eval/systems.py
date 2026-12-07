"""Canonical experiment matrix from the paper, including budgets and abstention policy."""
SYSTEMS = {
    "BM25": {"retrieval": "bm25", "k": 5},
    "dense": {"retrieval": "e5", "k": 5},
    "dense_rerank": {"retrieval": "e5+bge", "k": 5},
    "B1": {"retrieval": "initial_fixed", "k": 5, "abstains": False},
    "B2": {"retrieval": "initial_fixed", "k": 13, "abstains": False},
    "B2_prime": {"retrieval": "initial_fixed", "k": "rounded_mean_final_chunks_of_F_test", "abstains": False},
    "B3": {"retrieval": "initial_fixed", "k": 5, "judge": "single_pass_sufficiency", "abstains": True},
    "B4": {"retrieval": "per_requirement_top2", "candidate_k": 10, "maximum_chunks": 10, "verification": False, "targeted_loop": False, "abstains": False},
    "A1": {"pipeline": "coverage_only", "targeted_retrieval": False, "abstains": True},
    "A2": {"pipeline": "full_without_nli", "quote_check": True, "abstains": True},
    "F": {"pipeline": "full_seven_stage", "abstains": True},
}
SEEDS = (17, 42, 2026)
