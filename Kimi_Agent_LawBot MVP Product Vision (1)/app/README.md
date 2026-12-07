# LawBot legal research prototype

LawBot is a chat interface backed by the adaptive evidence-aware RAG method described in `Problem_Statement_and_Methodology_v4_2.docx`. Its research scope is statutory questions answered from official English BNS and BNSS texts. A sufficient answer is released only when every mandatory requirement passes a quote check and DeBERTa entailment check. Otherwise, the model receives only verified evidence and must provide a limited answer naming unresolved requirements.

## Research stack

- Qwen3-8B through local Ollama for extraction, requirement judgment, targeted queries and answer generation.
- `intfloat/e5-base-v2` with `query:` / `passage:` prefixes, FAISS `IndexFlatIP` over normalized embeddings, and `BAAI/bge-reranker-base`.
- `MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli` for requirement-support verification; default τ is 0.8 pending development-set selection.
- PyMuPDF provision parser, structure-first chunks (350 tokenizer tokens, 50 overlap), SQLite metadata and Python 3.11+.
- React/Vite chat and existing Hono/tRPC auth and conversation persistence.

The seven stages, retrieval limits, run logging, model settings, corpus commands and limitations are documented in [rag_service/README.md](rag_service/README.md).

## Run locally

1. Install the Node dependencies with `npm ci` and configure the existing auth/database values from `.env.example` in the ignored `.env` file.
2. Set up the Python service and local models using `rag_service/README.md`. Fetch and index the official India Code sources before starting the service.
3. In one terminal, run `python -m rag_service.service`. Confirm `http://127.0.0.1:8765/health` reports `ok: true`.
4. In another terminal, run `npm run dev` and open `http://localhost:3000`.

The app requires the configured database and auth environment for guest sessions and persistence. The RAG service binds to loopback and needs multiple GB of RAM and disk for model weights. There is no Gemini API dependency in the research pipeline; it follows the paper's local Qwen3/Ollama stack.

## Evaluation

`rag_eval/validate_annotations.py` validates the target 100-question dataset or minimum 50-question pilot. `rag_eval/systems.py` lists every paper comparison; `rag_eval/run_report.py` computes reported metrics and paired statistical comparisons from system prediction JSONL. The scorer is not a baseline executor. No gold questions, baseline predictions or legal-reviewer labels were included, so no research outcomes can be reported until those exist. See [rag_service/README.md](rag_service/README.md) for the annotation schema and exact evaluation workflow.

## Checks

Run `npm run check`, `npm test`, `npm run build`, and `python -m unittest rag_eval.test_metrics rag_service.test_pipeline`. Tests of the full model path additionally require the Python dependencies, downloaded models, Ollama model and indexed official corpus.
