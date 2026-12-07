import os
from pathlib import Path

# Load only missing values from the app-local ignored .env file. Never print values.
ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
if ENV_PATH.exists():
    allowed = {"OLLAMA_URL", "RAG_LLM_MODEL", "RAG_EMBEDDING_MODEL", "RAG_RERANKER_MODEL", "RAG_NLI_MODEL", "RAG_NLI_THRESHOLD", "RAG_SERVICE_PORT", "RAG_SEED"}
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#") or "=" not in entry:
            continue
        key, value = entry.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key in allowed and value and key not in os.environ:
            os.environ[key] = value

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("RAG_LLM_MODEL", "qwen3:8b")
EMBEDDING_MODEL = os.getenv("RAG_EMBEDDING_MODEL", "intfloat/e5-base-v2")
RERANKER_MODEL = os.getenv("RAG_RERANKER_MODEL", "BAAI/bge-reranker-base")
NLI_MODEL = os.getenv("RAG_NLI_MODEL", "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli")
NLI_THRESHOLD = float(os.getenv("RAG_NLI_THRESHOLD", "0.8"))
SEED = int(os.getenv("RAG_SEED", "42"))
INITIAL_CANDIDATES = 10
INITIAL_KEEP = 5
TARGET_CANDIDATES = 10
TARGET_PER_REQUIREMENT = 2
TARGET_PER_ROUND = 4
MAX_ADDITIONAL_ROUNDS = 2
MAX_NLI_TOKENS = 512
DISCLAIMER = "Educational decision support based only on the official English BNS and BNSS texts; not legal advice."
