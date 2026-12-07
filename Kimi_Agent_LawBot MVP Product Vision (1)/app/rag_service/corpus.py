"""Official India Code source downloads and structure-first provision parsing."""
import hashlib
import json
import re
import sqlite3
import urllib.request
from datetime import date
from pathlib import Path

from .schemas import Chunk
from .config import EMBEDDING_MODEL

ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = ROOT / "corpus"
DB_PATH = CORPUS_DIR / "chunks.sqlite3"
SOURCES = {
    "BNS": ("https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf", "Bharatiya Nyaya Sanhita, 2023"),
    "BNSS": ("https://www.indiacode.nic.in/bitstream/123456789/21544/1/the_bharatiya_nagarik_suraksha_sanhita%2C_2023.pdf", "Bharatiya Nagarik Suraksha Sanhita, 2023"),
}

def fetch_sources() -> dict:
    """Download the two declared official source PDFs and write provenance metadata."""
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    metadata = {"download_date": date.today().isoformat(), "sources": {}}
    for act, (url, title) in SOURCES.items():
        target = CORPUS_DIR / f"{act.lower()}.pdf"
        request = urllib.request.Request(
    url,
    headers={
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/pdf,*/*",
        "Referer": "https://www.indiacode.nic.in/",
    },
)
        with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as out:
            out.write(response.read())
        metadata["sources"][act] = {
            "title": title, "url": url, "download_date": metadata["download_date"],
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "bytes": target.stat().st_size,
        }
    (CORPUS_DIR / "source_manifest.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata

def _provisions(text: str):
    # India Code section headings are line-oriented. Retain section headings and all
    # following clauses, provisos and illustrations until the next section heading.
    matches = list(re.finditer(r"(?m)^\s*(\d{1,3})\.\s+([^\n]{2,220})$", text))
    candidates = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.start():end].strip()
        section = match.group(1)
        if len(body) > max(80, len(candidates.get(section, ""))):
            candidates[section] = body
    for section in sorted(candidates, key=int):
        yield section, candidates[section]

def parse_pdfs():
    import fitz
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL)
    chunks = []
    manifest = json.loads((CORPUS_DIR / "source_manifest.json").read_text(encoding="utf-8"))
    for act in SOURCES:
        pdf_path = CORPUS_DIR / f"{act.lower()}.pdf"
        with fitz.open(pdf_path) as pdf:
            page_texts = []
            ocr_pages = []
            for page_number, page in enumerate(pdf, 1):
                page_text = page.get_text("text").strip()
                if not page_text:
                    try:
                        page_text = page.get_textpage_ocr(language="eng", full=True).extractText().strip()
                    except Exception as exc:
                        raise RuntimeError(f"Text extraction failed on {act} PDF page {page_number}; English OCR also failed. Install Tesseract and its English data files.") from exc
                    ocr_pages.append(page_number)
                page_texts.append(page_text)
            text = "\n".join(page_texts)
        sections = list(_provisions(text))
        if not sections:
            raise RuntimeError(f"No statutory provisions were parsed from {act}. The PDF may be scanned; OCR and a parser review are required.")
        expected_count = {"BNS": 358, "BNSS": 531}[act]
        section_ids = {section for section, _ in sections}
        expected_ids = {str(section) for section in range(1, expected_count + 1)}
        if section_ids != expected_ids:
            missing = sorted(expected_ids - section_ids, key=int)
            extra = sorted(section_ids - expected_ids)
            raise RuntimeError(f"{act} section parser mismatch: found {len(section_ids)} distinct sections; missing={missing[:10]}, extra={extra[:10]}. Review text extraction and the parser.")
        source = manifest["sources"][act]
        source["ocr_pages"] = ocr_pages
        for section, provision in sections:
            token_ids = tokenizer.encode(provision, add_special_tokens=False)
            stride = 300  # 350-token window with 50-token overlap.
            for offset in range(0, len(token_ids), stride):
                window = token_ids[offset:offset + 350]
                if not window:
                    break
                content = tokenizer.decode(window, skip_special_tokens=True).strip()
                prefix = tokenizer.decode(token_ids[:offset], skip_special_tokens=True)
                markers = re.findall(r"\(([0-9]+[A-Za-z]?|[a-z]|[ivxlcdm]+)\)", prefix, flags=re.I)
                subsection = markers[-1] if markers else ""
                digest = hashlib.sha1(f"{act}:{section}:{offset}:{content}".encode()).hexdigest()[:16]
                chunks.append(Chunk(
                    chunk_id=f"{act}-{section}-{digest}", provision_id=f"{act}:{section}", act=act,
                    section=section, subsection=subsection, source_url=source["url"], source_date=source["download_date"], text=content,
                ))
                if offset + 350 >= len(token_ids):
                    break
    (CORPUS_DIR / "source_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute("CREATE TABLE IF NOT EXISTS chunks (chunk_id TEXT PRIMARY KEY, provision_id TEXT, act TEXT, section TEXT, subsection TEXT, source_url TEXT, source_date TEXT, text TEXT)")
        db.execute("DELETE FROM chunks")
        db.executemany("INSERT INTO chunks VALUES (:chunk_id,:provision_id,:act,:section,:subsection,:source_url,:source_date,:text)", [c.model_dump() for c in chunks])
    return chunks

def load_chunks() -> list[Chunk]:
    import sqlite3
    if not DB_PATH.exists():
        raise RuntimeError("BNS/BNSS index is missing. Run: python -m rag_service.corpus --fetch --index")
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        return [Chunk(**dict(row)) for row in db.execute("SELECT * FROM chunks")]

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--index", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        print(json.dumps(fetch_sources(), indent=2))
    if args.index:
        print(f"Indexed {len(parse_pdfs())} provision-aware chunks at {DB_PATH}")
