import unittest
from pydantic import ValidationError
from rag_eval.metrics import retrieval_metrics, requirement_coverage, sufficiency_metrics, wilson_interval, mcnemar_exact, select_nli_threshold
from rag_service.schemas import Extraction
from rag_eval.validate_annotations import validate_record
from rag_eval.metrics import answer_metrics, reviewer_metrics, three_seed_summary

class MetricsTests(unittest.TestCase):
    def test_retrieval_uses_chunk_precision_and_distinct_provision_recall(self):
        result = retrieval_metrics(["BNS:1", "BNS:1", "BNS:8"], {"BNS:1", "BNSS:2"}, k=3)
        self.assertAlmostEqual(result["precision_at_k"], 2 / 3)
        self.assertAlmostEqual(result["recall_at_k"], 1 / 2)
        self.assertEqual(result["reciprocal_rank"], 1.0)

    def test_coverage_is_requirement_level_and_mandatory_only(self):
        requirements = [
            {"mandatory": True, "supporting_provisions": ["BNS:1"]},
            {"mandatory": True, "supporting_provisions": ["BNSS:2"]},
            {"mandatory": False, "supporting_provisions": ["BNS:3"]},
        ]
        self.assertEqual(requirement_coverage(requirements, {"BNS:1"}), {"covered": 1, "total": 2, "coverage": 0.5})

    def test_sufficiency_and_intervals(self):
        result = sufficiency_metrics([True, True, False, False], [True, False, True, False])
        self.assertEqual((result["tp"], result["tn"], result["fp"], result["fn"]), (1, 1, 1, 1))
        low, high = wilson_interval(5, 10)
        self.assertLess(low, 0.5)
        self.assertGreater(high, 0.5)

    def test_exact_mcnemar(self):
        self.assertEqual(mcnemar_exact([True, False], [False, True]), 1.0)
        self.assertEqual(mcnemar_exact([True, True], [True, True]), 1.0)

    def test_threshold_selection_is_deterministic_and_limited_to_paper_candidates(self):
        selected, scores = select_nli_threshold([0.95, 0.91, 0.82, 0.76, 0.61, 0.49, 0.88, 0.72, 0.53, 0.99], [True, True, True, True, False, False, True, False, False, True])
        self.assertIn(selected, {0.5, 0.7, 0.8, 0.9})
        self.assertEqual(set(scores), {0.5, 0.7, 0.8, 0.9})
        self.assertEqual(selected, select_nli_threshold([0.95, 0.91, 0.82, 0.76, 0.61, 0.49, 0.88, 0.72, 0.53, 0.99], [True, True, True, True, False, False, True, False, False, True])[0])

    def test_annotation_rejects_malformed_provisions_and_missing_question(self):
        row={"id":"q1","split":"test","scope":"in_corpus","requirements":[{"id":"r1","description":"x","mandatory":True,"supporting_provisions":["BNS:103"]}]}
        self.assertIn("question is required", validate_record(row))
        row["question"]="What is the offence?"
        row["requirements"][0]["supporting_provisions"]=["IPC:302"]
        self.assertTrue(any("provision IDs" in x for x in validate_record(row)))
        row["scope"]="out_of_corpus"; row["out_of_corpus_type"]="partially"
        row["requirements"].append({"id":"r2","description":"excluded condition","mandatory":True,"supporting_provisions":[]})
        row["requirements"][0]["supporting_provisions"]=["BNS:103"]
        self.assertFalse(validate_record(row))

    def test_answer_and_seed_metrics_and_reviewer_scale(self):
        self.assertEqual(answer_metrics([True,False],[True,False])["selective_accuracy"],1.0)
        summary=three_seed_summary({1:[1.0],2:[0.0],3:[0.5]})
        self.assertEqual(summary["mean"],[0.5])
        self.assertIsNotNone(reviewer_metrics([{"correctness":2,"completeness":1,"faithfulness":0}])["faithfulness"]["mean"])

    def test_extraction_requires_unique_ids_and_a_mandatory_requirement(self):
        with self.assertRaises(ValidationError):
            Extraction.model_validate({"requirements": [
                {"id": "R1", "description": "first", "mandatory": False, "type": "other"},
            ]})
        with self.assertRaises(ValidationError):
            Extraction.model_validate({"requirements": [
                {"id": "R1", "description": "first", "mandatory": True, "type": "other"},
                {"id": "R1", "description": "duplicate", "mandatory": True, "type": "other"},
            ]})

if __name__ == "__main__":
    unittest.main()
