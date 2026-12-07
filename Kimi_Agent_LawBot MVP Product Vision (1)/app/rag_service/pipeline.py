"""Seven-stage requirement-driven controller described in the research paper."""
import json
import time
import threading
from . import prompts
from .config import INITIAL_CANDIDATES, INITIAL_KEEP, TARGET_CANDIDATES, TARGET_PER_REQUIREMENT, TARGET_PER_ROUND, MAX_ADDITIONAL_ROUNDS, DISCLAIMER
from .llm import OllamaQwen
from .retrieval import Retriever
from .schemas import Extraction, Coverage, CoverageEnvelope, AnswerResponse
from .verification import SupportVerifier, normalize_quote

def _chunk_view(chunk, scores):
    return {"chunk_id": chunk.chunk_id, "provision_id": chunk.provision_id, "act": chunk.act, "section": chunk.section, "source_url": chunk.source_url, "source_date": chunk.source_date, "dense_score": round(scores["dense"], 5), "rerank_score": round(scores["rerank"], 5), "text": chunk.text}

class EvidencePipeline:
    def __init__(self, chunks):
        self.chunks = chunks
        self.retriever = Retriever(chunks)
        self.llm = OllamaQwen()
        self.llm.check_ready()
        self.verifier = SupportVerifier()
        self._answer_lock = threading.Lock()

    def answer(self, question: str) -> dict:
        # Transformers models are shared by the service; serialize requests to avoid
        # concurrent inference races and memory spikes on demo hardware.
        with self._answer_lock:
            return self._answer(question)

    def _answer(self, question: str) -> dict:
        start = time.perf_counter()
        self.llm.call_count = 0
        # Stage 1: extraction sees only the user question.
        extraction = self.llm.json(prompts.EXTRACT.format(question=question), Extraction)
        requirements = extraction.requirements
        mandatory = [r for r in requirements if r.mandatory]
        # Stage 2: E5 top-10, BGE rerank, retain top 5.
        initial_candidates = self.retriever.retrieve(question, INITIAL_CANDIDATES, INITIAL_CANDIDATES)
        initial_ranked = initial_candidates[:INITIAL_KEEP]
        evidence = {hit.chunk.chunk_id: hit.chunk for hit in initial_ranked}
        scores = {hit.chunk.chunk_id: {"dense": hit.dense_score, "rerank": hit.rerank_score} for hit in initial_ranked}
        rankings = [_chunk_view(hit.chunk, {"dense": hit.dense_score, "rerank": hit.rerank_score}) for hit in initial_candidates]
        targeted_rankings = []
        traces = []

        def judge_verify(target_requirements):
            ids = {r.id for r in target_requirements}
            prompt = prompts.JUDGE.format(
                requirements=json.dumps([r.model_dump() for r in target_requirements], ensure_ascii=False),
                chunks=json.dumps([_chunk_view(c, scores[c.chunk_id]) for c in evidence.values()], ensure_ascii=False),
            )
            result = self.llm.json(prompt, CoverageEnvelope)
            by_id = {c.requirement_id: c for c in result.coverage if c.requirement_id in ids}
            verified = set(); statuses = {}
            for requirement in target_requirements:
                decision = by_id.get(requirement.id, Coverage(requirement_id=requirement.id, status="unsupported"))
                statuses[requirement.id] = decision
                chunk = evidence.get(decision.chunk_id or "")
                if chunk:
                    valid, probability, reason = self.verifier.verify(decision, chunk)
                    quote_valid = bool(decision.quote.strip()) and normalize_quote(decision.quote) in normalize_quote(chunk.text)
                    traces.append({"requirement_id": requirement.id, "chunk_id": chunk.chunk_id, "quote_valid": quote_valid, "nli_probability": probability, "verified": valid, "verification_reason": reason})
                    if valid:
                        verified.add(requirement.id)
                else:
                    traces.append({"requirement_id": requirement.id, "chunk_id": None, "quote_valid": False, "nli_probability": None, "verified": False, "verification_reason": "no_cited_chunk"})
            return verified, statuses

        # Stages 3-4: requirement coverage judgment followed by quote and NLI checks.
        verified, statuses = judge_verify(requirements)
        gaps = [r for r in mandatory if r.id not in verified]
        # Stage 5: at most two rounds, at most two unique candidates per gap and four per round.
        rounds = 0
        while gaps and rounds < MAX_ADDITIONAL_ROUNDS:
            rounds += 1
            additions = []
            for requirement in gaps:
                query = self.llm.query(prompts.QUERY.format(question=question, requirement=requirement.description))
                candidates = self.retriever.retrieve(query, TARGET_CANDIDATES, TARGET_CANDIDATES, set(evidence))
                targeted_rankings.append({"round": rounds, "requirement_id": requirement.id, "query": query,
                    "candidates": [_chunk_view(hit.chunk, {"dense": hit.dense_score, "rerank": hit.rerank_score}) for hit in candidates]})
                additions.extend(candidates[:TARGET_PER_REQUIREMENT])
            unique = []
            seen = set(evidence)
            for hit in additions:
                if hit.chunk.chunk_id not in seen:
                    seen.add(hit.chunk.chunk_id); unique.append(hit)
                if len(unique) >= TARGET_PER_ROUND:
                    break
            if not unique:
                break
            for hit in unique:
                evidence[hit.chunk.chunk_id] = hit.chunk
                scores[hit.chunk.chunk_id] = {"dense": hit.dense_score, "rerank": hit.rerank_score}
            verified_now, statuses_now = judge_verify(gaps)
            verified |= verified_now; statuses.update(statuses_now)
            gaps = [r for r in mandatory if r.id not in verified]

        # Stage 6: release is a deterministic all-mandatory verified rule.
        if len(evidence) > 13:
            raise RuntimeError(f"evidence budget violated: {len(evidence)} chunks (maximum 13)")
        if any(r.id not in verified for r in mandatory) and not gaps:
            raise RuntimeError("sufficiency invariant violated: an unverified mandatory requirement was not marked unresolved")
        decision = "SUFFICIENT" if all(r.id in verified for r in mandatory) else "INSUFFICIENT"
        verified_evidence = []
        for trace in traces:
            if not trace["verified"]:
                continue
            chunk = evidence.get(trace["chunk_id"])
            status = statuses.get(trace["requirement_id"])
            if chunk and status:
                verified_evidence.append({"requirement_id": trace["requirement_id"], "chunk_id": chunk.chunk_id, "act": chunk.act, "section": chunk.section, "quote": status.quote, "source_url": chunk.source_url})
        # Stage 7: generation receives only evidence which passed both verification checks.
        unresolved = [r.description for r in gaps]
        answer = self.llm.generate(prompts.ANSWER.format(question=question, decision=decision, unresolved=json.dumps(unresolved), evidence=json.dumps(verified_evidence, ensure_ascii=False)))
        if decision == "INSUFFICIENT" and not unresolved:
            unresolved = ["one or more mandatory requirements could not be verified"]
        if decision == "INSUFFICIENT":
            answer += "\n\nUnresolved mandatory requirements: " + "; ".join(unresolved)
        requirements_out = []
        for requirement in requirements:
            status = statuses.get(requirement.id)
            requirements_out.append({**requirement.model_dump(), "status": status.status if status else "unsupported", "verified": requirement.id in verified})
        # Post-hoc citation quote check; exact string membership after whitespace normalization.
        citations_valid = all(e["quote"] and " ".join(e["quote"].split()) in " ".join(evidence[e["chunk_id"]].text.split()) for e in verified_evidence)
        nli_pairs = sum(t["nli_probability"] is not None or t["verification_reason"] == "nli_pair_over_512_tokens" for t in traces)
        nli_overlength = sum(t["verification_reason"] == "nli_pair_over_512_tokens" for t in traces)
        return AnswerResponse(
            decision=decision, answer=answer + "\n\n" + DISCLAIMER, requirements=requirements_out,
            evidence=[{"chunkId": e["chunk_id"], "act": e["act"], "section": e["section"], "quote": e["quote"], "sourceUrl": e["source_url"]} for e in verified_evidence],
            metrics={"rounds": rounds, "initial_chunks": len(initial_ranked), "added_chunks": len(evidence) - len(initial_ranked), "final_chunks": len(evidence), "llm_calls": self.llm.call_count, "elapsed_seconds": round(time.perf_counter() - start, 3), "nli_pairs": nli_pairs, "nli_overlength_pairs": nli_overlength, "nli_overlength_rate": nli_overlength / nli_pairs if nli_pairs else 0.0, "citations_valid": citations_valid, "initial_ranking": rankings, "targeted_rankings": targeted_rankings, "verification_log": traces},
        ).model_dump()

