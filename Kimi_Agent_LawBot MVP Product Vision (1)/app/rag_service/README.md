# LawBot research RAG service

This local service implements the full seven-stage F pipeline; it does not call a hosted API. Hono forwards requests to the loopback Python service. The gold annotation directory is separate and never imported by `rag_service`.

## Setup and run

From `app/` in PowerShell, use Python 3.11 (the pinned ML stack is not verified on Python 3.13):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r rag_service\requirements.txt
ollama pull qwen3:8b
python -m rag_service.corpus --fetch --index
python -m rag_service.service
```

Set `RAG_LLM_MODEL=qwen3:4b` only if Qwen3-8B cannot run; use that same model for every compared system and document the deviation. Required local packages include FAISS, PyMuPDF, sentence-transformers, transformers, torch and rank-bm25. Model downloads from Hugging Face, Ollama, Tesseract (OCR fallback), RAM/disk capacity and access to India Code are prerequisites. Start the web client in another terminal with `npm run dev`; `/health` must report `ok: true` before the UI can answer.

Corpus generation fetches the official English BNS and BNSS URLs encoded in `corpus.py`, stores retrieval chunks and SQLite metadata under ignored `corpus/`, and writes PDF SHA-256 and download dates to `source_manifest.json`. Digital text extraction uses PyMuPDF; OCR is invoked only for pages without extractable text. The parser currently validates 358 BNS and 531 BNSS sections; inspect its output and OCR page list before research use. A parser mismatch stops indexing rather than silently accepting partial law text.

## Configuration and safeguards

Copy `.env.example` to `.env` only for local configuration. The research stack reads only allow-listed RAG configuration; it does not read or use Gemini/API keys. Qwen3 runs through Ollama with `/no_think`, temperature 0.7, top-p 0.8, top-k 20, min-p 0, context 8192 and configurable `RAG_SEED` (default 42). Use seeds 17, 42 and 2026 for the three final runs. Defaults are E5-base-v2, normalized embeddings in FAISS IndexFlatIP, BGE reranking and DeBERTa NLI. The NLI default τ=0.8 is provisional until selected using development-only five-fold CV over `{0.5, 0.7, 0.8, 0.9}`; ties select the higher threshold. Freeze it before test evaluation.

The controller uses at most five requirements, top 10 initial candidates then top five, targeted top 10 per query, at most two new chunks per gap and four per round, at most two rounds, and no more than 13 evidence chunks. An answer is released as SUFFICIENT only when all mandatory requirements have exact-quote and NLI-verified support.

## Annotations and evaluation

The repository contains no gold questions, requirement labels or independent legal-reviewer ratings. Do not create results from guessed labels. Author/validate annotations separately as JSONL with `id`, `split`, `scope`, `question`, optional `out_of_corpus_type` (`fully` or `partially` for out-of-corpus rows), and 1-5 `requirements` objects containing `id`, `description`, boolean `mandatory`, and `supporting_provisions` (e.g. `BNS:103`; empty only where no in-corpus support exists. A partially out-of-corpus question must include both supported and unsupported mandatory requirements; a fully out-of-corpus question has no mandatory in-corpus support). The validator enforces either the 100-question target (20 development/80 test) or the paper's minimum 50-question pilot (10 development/at least 40 test). Target composition is 30 single-requirement, 30 multi-requirement and 20 out-of-corpus test questions; out-of-corpus questions include both fully and partially unsupported cases. Maintain annotations outside runtime directories.

```powershell
python -m rag_eval.validate_annotations path\to\gold.jsonl
python -m unittest discover -s rag_eval -p 'test_*.py'
python -m unittest discover -s rag_service -p 'test_*.py'
```

`rag_eval/systems.py` records the paper's required comparison matrix: BM25-only, dense-only, dense+rerank at K=5, B1, B2, B2-prime, B3, B4, A1, A2 and F. `rag_eval/run_report.py` scores *system-produced* predictions against gold, writes metrics, the 10,000-resample paired bootstrap, Wilson intervals and exact McNemar comparison. It does not itself run missing baseline implementations or generate gold annotations. Prediction JSONL schema is documented in that module. Three seeds are 17, 42 and 2026. Legal-reviewer ratings use the paper's 0=poor, 1=partial, 2=good scale and must be supplied independently.

Until the dataset, baseline prediction runs, blinded legal review and local inference prerequisites are present, no research evaluation result is available. The current environment check reports missing `faiss`; official PDFs/index and Ollama model are also unavailable, so a real model-backed episode cannot yet be claimed.
