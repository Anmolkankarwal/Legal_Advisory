"""Controller tests use light fakes; model behaviour is evaluated separately."""
import sys
import types
import unittest

from rag_service.schemas import Chunk, Coverage, CoverageEnvelope, Extraction, Requirement

retrieval_stub = types.ModuleType("rag_service.retrieval")
verification_stub = types.ModuleType("rag_service.verification")

class Hit:
    def __init__(self, chunk):
        self.chunk, self.dense_score, self.rerank_score = chunk, 0.8, 0.9

class FakeRetriever:
    targeted_results = []
    def __init__(self, chunks):
        self.initial = chunks[:5]
    def retrieve(self, query, candidates=10, keep=5, excluded=None):
        if excluded:
            return self.targeted_results
        return [Hit(c) for c in self.initial[:keep]]

class FakeVerifier:
    def verify(self, judgment, chunk):
        valid_quote = " ".join(judgment.quote.split()) in " ".join(chunk.text.split())
        if judgment.status == "supported" and valid_quote:
            return True, 0.95, None
        return False, None, "quote_not_found" if not valid_quote else "not_judged_supported"

retrieval_stub.Retriever = FakeRetriever
verification_stub.SupportVerifier = FakeVerifier
verification_stub.normalize_quote = lambda value: " ".join(value.split())
sys.modules["rag_service.retrieval"] = retrieval_stub
sys.modules["rag_service.verification"] = verification_stub
import rag_service.pipeline as pipeline_module
from rag_service.pipeline import EvidencePipeline

def make_chunk(act, section, text):
    return Chunk(chunk_id=f"{act}-{section}", provision_id=f"{act}:{section}", act=act, section=section,
                 source_url="https://www.indiacode.nic.in/test.pdf", source_date="2026-10-25", text=text)

class FakeLLM:
    call_count = 0
    def __init__(self, target_chunk=None):
        self.judgments = 0
        self.target_chunk = target_chunk
    def check_ready(self):
        return None
    def json(self, prompt, schema):
        self.call_count += 1
        if schema is Extraction:
            return Extraction(requirements=[
                Requirement(id="R1", description="the offence definition", mandatory=True, type="definition"),
                Requirement(id="R2", description="arrest procedure", mandatory=True, type="procedure"),
            ])
        self.judgments += 1
        if self.judgments == 1:
            return CoverageEnvelope(coverage=[
                Coverage(requirement_id="R1", status="supported", chunk_id="BNS-1", quote="Theft provision text", support_statement="The chunk states the offence definition."),
                Coverage(requirement_id="R2", status="unsupported"),
            ])
        return CoverageEnvelope(coverage=[
            Coverage(requirement_id="R2", status="supported", chunk_id="BNSS-2", quote="Arrest provision text", support_statement="The chunk states the arrest procedure."),
        ])
    def query(self, prompt):
        self.call_count += 1
        return "targeted procedure query"
    def generate(self, prompt):
        self.call_count += 1
        return "Answer grounded in the verified provisions."

pipeline_module.OllamaQwen = FakeLLM

class PipelineControllerTests(unittest.TestCase):
    def setUp(self):
        self.chunks = [make_chunk("BNS", str(i), "Theft provision text") for i in range(5)]
        self.target = make_chunk("BNSS", "2", "Arrest provision text")
        FakeRetriever.targeted_results = [Hit(self.target)]
        self.pipeline = EvidencePipeline(self.chunks)
        self.pipeline.llm = FakeLLM(self.target)

    def test_targeted_retrieval_closes_gap_before_answer_release(self):
        result = self.pipeline.answer("What is the offence and when can arrest happen?")
        self.assertEqual(result["decision"], "SUFFICIENT")
        self.assertEqual(result["metrics"]["rounds"], 1)
        self.assertEqual({e["act"] for e in result["evidence"]}, {"BNS", "BNSS"})
        self.assertTrue(all(item["verified"] for item in result["requirements"]))

    def test_no_new_chunk_keeps_mandatory_requirement_insufficient(self):
        FakeRetriever.targeted_results = []
        try:
            result = self.pipeline.answer("What is the offence and when can arrest happen?")
            self.assertEqual(result["decision"], "INSUFFICIENT")
            self.assertLessEqual(result["metrics"]["final_chunks"], 13)
            self.assertEqual(result["metrics"]["added_chunks"], 0)
        finally:
            FakeRetriever.targeted_results = [Hit(self.target)]

    def test_quote_mismatch_keeps_requirement_unverified(self):
        self.pipeline.llm = FakeLLM(self.target)
        original = FakeVerifier.verify
        def mismatch(self, judgment, chunk):
            if judgment.requirement_id == "R1":
                return False, None, "quote_not_found"
            return original(self, judgment, chunk)
        FakeVerifier.verify = mismatch
        try:
            result = self.pipeline.answer("What is the offence and when can arrest happen?")
            self.assertEqual(result["decision"], "INSUFFICIENT")
            self.assertFalse(result["requirements"][0]["verified"])
        finally:
            FakeVerifier.verify = original

if __name__ == "__main__":
    unittest.main()
