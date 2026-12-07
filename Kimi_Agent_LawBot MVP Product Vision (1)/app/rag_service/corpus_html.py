import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup
from transformers import AutoTokenizer

from .config import EMBEDDING_MODEL
from .schemas import Chunk

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"
DB_PATH = CORPUS / "chunks.sqlite3"

SOURCES = {
    "BNS": {
        "file": "bns_chapters.html",
        "url": "https://www.ncrb.mha.gov.in/uploads/SankalanPortal/ChaptersBNS.html",
        "title": "Bharatiya Nyaya Sanhita, 2023",
        "expected": 358,
    },
    "BNSS": {
        "file": "bnss_chapters.html",
        "url": "https://www.ncrb.mha.gov.in/uploads/SankalanPortal/ChaptersBNSS.html",
        "title": "Bharatiya Nagarik Suraksha Sanhita, 2023",
        "expected": 531,
    },
}

def extract_sections(act, info):
    path = CORPUS / info["file"]
    if not path.exists():
        raise FileNotFoundError(f"Missing source HTML: {path}")

    raw = path.read_bytes()
    soup = BeautifulSoup(raw, "html.parser")

    sections = {}
    for anchor in soup.find_all(id=True):
        section_id = anchor.get("id", "").strip()
        if not section_id.isdigit():
            continue

        number = int(section_id)
        if not 1 <= number <= info["expected"]:
            continue

        # NCRB pages use a section-number span as the provision container.
        text = anchor.get_text(" ", strip=True)
        text = " ".join(text.split())

        if text:
            sections[str(number)] = text

    expected_ids = {str(n) for n in range(1, info["expected"] + 1)}
    found_ids = set(sections)
    missing = sorted(expected_ids - found_ids, key=int)

    if missing:
        raise ValueError(f"{act}: missing section IDs: {missing[:20]}")

    if len(sections) != info["expected"]:
        raise ValueError(
            f"{act}: expected {info['expected']} sections, got {len(sections)}"
        )

    return sections, hashlib.sha256(raw).hexdigest(), len(raw)


def make_chunks(tokenizer, act, sections, info, source_date):
    chunks = []
    for section, provision in sections.items():
        token_ids = tokenizer.encode(
            provision, add_special_tokens=False
        )

        if not token_ids:
            raise ValueError(f"{act} section {section} has no tokens")

        window_size = 350
        overlap = 50
        stride = window_size - overlap

        for offset in range(0, len(token_ids), stride):
            window = token_ids[offset:offset + window_size]
            content = tokenizer.decode(
                window,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            ).strip()

            if not content:
                continue

            prefix = tokenizer.decode(
                token_ids[:offset],
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )

            chunks.append(Chunk(
                chunk_id=f"{act}-{section}-{offset}",
                provision_id=f"{act}:{section}",
                act=act,
                section=section,
                subsection="",
                source_url=info["url"],
                source_date=source_date,
                text=content,
            ))

            if offset + window_size >= len(token_ids):
                break

    return chunks


def build_index():
    CORPUS.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL)
    source_date = date.today().isoformat()

    all_chunks = []
    manifest = {
        "source_type": "NCRB Sankalan Portal HTML",
        "embedding_tokenizer": EMBEDDING_MODEL,
        "created_date": source_date,
        "sources": {},
        "validation": {},
    }

    for act, info in SOURCES.items():
        print(f"Extracting {act}...")
        sections, digest, byte_count = extract_sections(act, info)
        chunks = make_chunks(tokenizer, act, sections, info, source_date)

        all_chunks.extend(chunks)
        manifest["sources"][act] = {
            "title": info["title"],
            "url": info["url"],
            "file": info["file"],
            "sha256": digest,
            "bytes": byte_count,
            "section_count": len(sections),
        }
        manifest["validation"][act] = {
            "expected_sections": info["expected"],
            "extracted_sections": len(sections),
            "empty_sections": 0,
        }

        print(
            f"{act}: {len(sections)} sections, "
            f"{len(chunks)} chunks"
        )

    if not all_chunks:
        raise ValueError("No chunks generated; database was not changed.")

    # Build a temporary database first. Existing DB remains untouched
    # unless every extraction and insertion succeeds.
    fd, temp_name = tempfile.mkstemp(
        prefix="chunks_temp_", suffix=".sqlite3", dir=CORPUS
    )
    os.close(fd)
    temp_path = Path(temp_name)

    
    try:
        conn = sqlite3.connect(temp_path)
        try:
            conn.execute("""
                CREATE TABLE chunks (
                    chunk_id TEXT PRIMARY KEY,
                    provision_id TEXT,
                    act TEXT,
                    section TEXT,
                    subsection TEXT,
                    source_url TEXT,
                    source_date TEXT,
                    text TEXT
                )
            """)
            conn.executemany("""
                INSERT INTO chunks
                (chunk_id, provision_id, act, section, subsection,
                 source_url, source_date, text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, [
                (
                    c.chunk_id, c.provision_id, c.act, c.section,
                    c.subsection, c.source_url, c.source_date, c.text
                )
                for c in all_chunks
            ])
            conn.commit()
        finally:
            conn.close()

        manifest["validation"]["total_chunks"] = len(all_chunks)
        manifest["validation"]["database_rows"] = len(all_chunks)

        manifest_path = CORPUS / "source_manifest.json"
        manifest_temp = CORPUS / "source_manifest.tmp"
        manifest_temp.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        os.replace(temp_path, DB_PATH)
        os.replace(manifest_temp, manifest_path)

    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except PermissionError:
                print(f"Temporary database remains at: {temp_path}")



if __name__ == "__main__":
    build_index()

