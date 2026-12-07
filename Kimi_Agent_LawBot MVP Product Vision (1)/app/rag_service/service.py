"""Small standard-library HTTP wrapper so the existing Hono app can call the RAG core."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import config

class ServiceState:
    pipeline = None
    error = None

def initialize():
    try:
        from .corpus import load_chunks
        from .pipeline import EvidencePipeline
        ServiceState.pipeline = EvidencePipeline(load_chunks())
        ServiceState.error = None
    except Exception as exc:
        ServiceState.error = str(exc)

class Handler(BaseHTTPRequestHandler):
    def _json(self, status, body):
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "http://localhost:3000")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path != "/health":
            self._json(404, {"error": "not_found"}); return
        self._json(200 if ServiceState.pipeline else 503, {
            "ok": ServiceState.pipeline is not None,
            "pipeline": "requirement-aware-rag-v1",
            "error": ServiceState.error,
        })

    def do_POST(self):
        if self.path != "/v1/answer":
            self._json(404, {"error": "not_found"}); return
        if not ServiceState.pipeline:
            self._json(503, {"error": ServiceState.error or "pipeline_not_ready"}); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 32_000:
                self._json(413, {"error": "invalid_request_size"}); return
            value = json.loads(self.rfile.read(length))
            question = value.get("question") if isinstance(value, dict) else None
            if not isinstance(question, str) or not question.strip() or len(question) > 4000:
                self._json(400, {"error": "question_must_be_1_to_4000_characters"}); return
            result = ServiceState.pipeline.answer(question.strip())
            self._json(200, result)
        except Exception as exc:
            print("[rag-service] request failed: " + str(exc)[:500], flush=True)
            self._json(500, {"error": "pipeline_failed", "detail": str(exc)[:500]})

    def log_message(self, fmt, *args):
        print("[rag-service] " + fmt % args, flush=True)

def serve():
    initialize()
    host = "127.0.0.1"
    port = int(__import__("os").getenv("RAG_SERVICE_PORT", "8765"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"LawBot RAG service listening on http://{host}:{port}; ready={ServiceState.pipeline is not None}", flush=True)
    if ServiceState.error:
        print("Pipeline initialization failed: " + ServiceState.error, flush=True)
        print("Install rag_service/requirements.txt, fetch/index the official corpus, and pull the configured Ollama model.", flush=True)
    server.serve_forever()

if __name__ == "__main__":
    serve()
