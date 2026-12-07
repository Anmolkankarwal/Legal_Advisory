"""Dense E5 retrieval, BGE cross-encoder reranking, and optional BM25 baseline."""
import numpy as np
import faiss
from dataclasses import dataclass
from sentence_transformers import SentenceTransformer, CrossEncoder
from .schemas import Chunk
from .config import EMBEDDING_MODEL, RERANKER_MODEL

@dataclass
class RetrievalHit:
    chunk: Chunk
    dense_score: float
    rerank_score: float

class Retriever:
    def __init__(self, chunks: list[Chunk]):
        if not chunks:
            raise RuntimeError("No statutory chunks are indexed.")
        self.chunks = chunks
        self.encoder = SentenceTransformer(EMBEDDING_MODEL)
        self.reranker = CrossEncoder(RERANKER_MODEL)
        vectors = self.encoder.encode(["passage: " + c.text for c in chunks], normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=True).astype("float32")
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)

    def retrieve(self, query: str, candidates: int = 10, keep: int = 5, excluded: set[str] | None = None) -> list[RetrievalHit]:
        q = self.encoder.encode(["query: " + query], normalize_embeddings=True, convert_to_numpy=True).astype("float32")
        scores, ids = self.index.search(q, min(candidates + len(excluded or set()), len(self.chunks)))
        pool = [(self.chunks[int(i)], float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0 and self.chunks[int(i)].chunk_id not in (excluded or set())]
        pool = pool[:candidates]
        if not pool:
            return []
        ranked = self.reranker.predict([(query, chunk.text) for chunk, _ in pool], show_progress_bar=False)
        return [RetrievalHit(chunk, dense_score, float(rerank_score)) for (chunk, dense_score), rerank_score in sorted(zip(pool, ranked), key=lambda pair: pair[1], reverse=True)[:keep]]

    def bm25(self, query: str, keep: int = 5):
        from rank_bm25 import BM25Okapi
        corpus = [c.text.lower().split() for c in self.chunks]
        scores = BM25Okapi(corpus).get_scores(query.lower().split())
        order = np.argsort(scores)[::-1][:keep]
        return [(self.chunks[int(i)], float(scores[i])) for i in order if scores[i] > 0]
