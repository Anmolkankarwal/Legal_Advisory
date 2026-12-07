"""Qwen3 through the local Ollama HTTP API; no hosted API key is used."""
import json
import re
import urllib.request
from .config import LLM_MODEL, OLLAMA_URL, SEED

class OllamaQwen:
    def __init__(self):
        self.call_count = 0

    def check_ready(self) -> None:
        request = urllib.request.Request(OLLAMA_URL.rstrip("/") + "/api/tags")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                models = json.loads(response.read()).get("models", [])
            available = {model.get("name") for model in models}
            if LLM_MODEL not in available:
                raise RuntimeError(f"Ollama is reachable but {LLM_MODEL} is not pulled. Run: ollama pull {LLM_MODEL}")
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Ollama is not reachable at {OLLAMA_URL}. Start Ollama and pull {LLM_MODEL}.") from exc

    def generate(self, prompt: str, *, json_mode: bool = False) -> str:
        self.call_count += 1
        body = json.dumps({
            "model": LLM_MODEL,
            "prompt": "/no_think\n" + prompt,
            "stream": False,
            **({"format": "json"} if json_mode else {}),
            "options": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "seed": SEED, "num_ctx": 8192},
        }).encode()
        request = urllib.request.Request(OLLAMA_URL.rstrip("/") + "/api/generate", data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return json.loads(response.read()) ["response"].strip()
        except Exception as exc:
            raise RuntimeError(f"Could not call Ollama model {LLM_MODEL}. Ensure Ollama is running and the model is pulled.") from exc

    def json(self, prompt: str, schema):
        for attempt in range(2):
            raw = self.generate(prompt, json_mode=True)
            try:
                value = json.loads(raw)
                return schema.model_validate(value)
            except Exception:
                if attempt:
                    raise ValueError("Qwen returned invalid JSON after the one permitted formatting retry.")
                prompt = "Return only valid JSON matching the schema. Do not include prose or markdown.\n" + prompt + "\nPrevious output to repair (do not answer from it):\n" + raw

    def query(self, prompt: str) -> str:
        text = self.generate(prompt, json_mode=False)
        return re.sub(r"^```(?:text)?\s*|\s*```$", "", text, flags=re.I).strip().strip('"')
