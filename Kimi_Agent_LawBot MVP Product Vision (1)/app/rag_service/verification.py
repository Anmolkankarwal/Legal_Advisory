"""Pre-answer support verification: exact quote, NLI entailment and token ceiling."""
import re
from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline
from .config import MAX_NLI_TOKENS, NLI_MODEL, NLI_THRESHOLD
from .schemas import Chunk, Coverage

def normalize_quote(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()

class SupportVerifier:
    def __init__(self):
        self.tokenizer = AutoTokenizer.from_pretrained(NLI_MODEL)
        model = AutoModelForSequenceClassification.from_pretrained(NLI_MODEL)
        self.classifier = pipeline("text-classification", model=model, tokenizer=self.tokenizer, device=-1)
        self.entailment_label = next((label for label in model.config.id2label.values() if "entail" in label.lower()), None)
        if not self.entailment_label:
            raise RuntimeError("Configured NLI model has no entailment label.")

    def verify(self, judgment: Coverage, chunk: Chunk) -> tuple[bool, float | None, str | None]:
        if judgment.status != "supported" or not judgment.quote.strip() or not judgment.support_statement.strip():
            return False, None, "not_judged_supported"
        if normalize_quote(judgment.quote) not in normalize_quote(chunk.text):
            return False, None, "quote_not_found"
        pair = self.tokenizer(chunk.text, judgment.support_statement, add_special_tokens=True, truncation=False)
        if len(pair["input_ids"]) > MAX_NLI_TOKENS:
            return False, None, "nli_pair_over_512_tokens"
        scores = self.classifier({"text": chunk.text, "text_pair": judgment.support_statement}, truncation=False, top_k=None)[0]
        entailment = next((float(result["score"]) for result in scores if result["label"].lower() == self.entailment_label.lower()), 0.0)
        return entailment >= NLI_THRESHOLD, entailment, None
