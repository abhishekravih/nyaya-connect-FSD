"""
NyayaConnect: Automated Statutory Corpus PDF Ingestion Pipeline (Reviewer Item 3)
Extracts, structures, and chunks official India Code Bare Act PDFs (BNS, BNSS, CPA, RTI).

Usage:
    python ingest_statutes.py --pdf data/bnss_2023.pdf --statute "BNSS 2023"
    python ingest_statutes.py --list-sources
"""

import os
import re
import json
import argparse
from typing import List, Dict, Any, Optional

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

# Curated registry of official India Code Gazette URLs for key modern enactments
OFFICIAL_STATUTE_REGISTRY = {
    "BNSS 2023": {
        "title": "Bharatiya Nagarik Suraksha Sanhita, 2023",
        "act_number": "Act No. 46 of 2023",
        "total_sections": 531,
        "source_url": "https://www.indiacode.nic.in/handle/123456789/20063",
        "section_regex": r"(?:Section\s+|Sec\.\s+)(\d+[A-Z]?)\.?\s*([^\n]+)?",
        "source_type": "Statute"
    },
    "BNS 2023": {
        "title": "Bharatiya Nyaya Sanhita, 2023",
        "act_number": "Act No. 45 of 2023",
        "total_sections": 358,
        "source_url": "https://www.indiacode.nic.in/handle/123456789/20062",
        "section_regex": r"(?:Section\s+|Sec\.\s+)(\d+[A-Z]?)\.?\s*([^\n]+)?",
        "source_type": "Statute"
    },
    "CPA 2019": {
        "title": "Consumer Protection Act, 2019",
        "act_number": "Act No. 35 of 2019",
        "total_sections": 107,
        "source_url": "https://www.indiacode.nic.in/handle/123456789/15256",
        "section_regex": r"(?:Section\s+|Sec\.\s+)(\d+[A-Z]?)\.?\s*([^\n]+)?",
        "source_type": "Statute"
    },
    "RTI 2005": {
        "title": "Right to Information Act, 2005",
        "act_number": "Act No. 22 of 2005",
        "total_sections": 31,
        "source_url": "https://www.indiacode.nic.in/handle/123456789/2065",
        "section_regex": r"(?:Section\s+|Sec\.\s+)(\d+[A-Z]?)\.?\s*([^\n]+)?",
        "source_type": "Statute"
    }
}


def _clean_gazette_page_text(raw_text: str) -> str:
    """Strips Gazette running headers/footers and hyphenated line breaks without altering statutory text."""
    cleaned_lines: List[str] = []
    for ln in raw_text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if re.match(r"^(?:THE\s+GAZETTE\s+OF\s+INDIA\s+EXTRAORDINARY|EXTRAORDINARY|PART\s+II|\[PART\s+II|SEC\.\s*1\]|PUBLISHED\s+BY\s+AUTHORITY)$", s, re.I):
            continue
        if re.match(r"^(?:Right\s+to\s+Information\s+Act,\s*2005\.?|\(Chapter\s+[IVXLCDM]+\.?.*|\(The\s+(?:First|Second)\s+Schedule\.\))$", s, re.I):
            continue
        if re.fullmatch(r"\d{1,3}", s):
            continue
        cleaned_lines.append(s)
    return "\n".join(cleaned_lines)


def _split_oversized_chunk(header_prefix: str, body: str, max_len: int = 2600) -> List[str]:
    """Splits long sections (> max_len chars) along line/sentence boundaries while keeping length >= 150."""
    full = f"{header_prefix}\n{body}".strip()
    if len(full) <= max_len:
        return [full]

    parts: List[str] = []
    avail = max_len - len(header_prefix) - 10
    cursor = 0
    while cursor < len(body):
        end = min(cursor + avail, len(body))
        if end < len(body):
            split_at = body.rfind("\n", cursor + 200, end)
            if split_at == -1:
                split_at = body.rfind(". ", cursor + 200, end)
                if split_at != -1:
                    split_at += 1
            if split_at == -1:
                split_at = body.rfind(" ", cursor + 200, end)
            if split_at > cursor + 150:
                end = split_at
        piece = body[cursor:end].strip()
        if piece:
            parts.append(f"{header_prefix}\n{piece}")
        cursor = end
        while cursor < len(body) and body[cursor] in " \n\r\t":
            cursor += 1
    # Merge tiny tail back if < 150 chars and fits or rebalance
    if len(parts) >= 2 and len(parts[-1]) < 150:
        tail = parts.pop()
        if len(parts[-1]) + len(tail) <= 2750:
            parts[-1] = parts[-1] + " " + tail.split("\n", 1)[-1]
        else:
            # Steal some chars from previous part
            prev_body = parts[-1].split("\n", 1)[-1]
            cut = prev_body.rfind(" ", 0, max(100, len(prev_body) - 220))
            if cut > 100:
                parts[-1] = f"{header_prefix}\n{prev_body[:cut].strip()}"
                parts.append(f"{header_prefix}\n{prev_body[cut:].strip()} {tail.split(chr(10), 1)[-1]}")
            else:
                parts.append(tail)
    return parts


def parse_statute_pdf(
    pdf_path: str,
    statute_key: str = "BNSS 2023",
    allowed_sections: Optional[set] = None,
    stop_before_markers: Optional[List[str]] = None,
    start_page: int = 0,
) -> List[Dict[str, Any]]:
    """
    Parses an official Bare Act PDF into section-level structured RAG chunks
    guaranteed to conform to 150 <= char_len <= 2800 and carrying `provisions` tags.
    """
    if not fitz:
        raise ImportError("PyMuPDF (fitz) is required for PDF statutory parsing. Run: pip install pymupdf")

    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"Statute PDF not found at: {pdf_path}")

    registry_info = OFFICIAL_STATUTE_REGISTRY.get(statute_key, {
        "title": statute_key,
        "section_regex": r"(?:Section\s+|Sec\.\s+)(\d+[A-Z]?)\.?\s*([^\n]+)?",
        "source_type": "Statute"
    })
    short_code = statute_key.split()[0]  # CPA, RTI, BNSS, BNS

    doc = fitz.open(pdf_path)
    full_pages: List[str] = []
    page_offsets: List[tuple] = []

    running_len = 0
    for page_num in range(start_page, len(doc)):
        raw_page = doc[page_num].get_text("text")
        if stop_before_markers and any(m in raw_page for m in stop_before_markers):
            break
        cleaned = _clean_gazette_page_text(raw_page)
        if not cleaned:
            continue
        page_offsets.append((page_num + 1, running_len))
        full_pages.append(cleaned)
        running_len += len(cleaned) + 1

    complete_content = "\n".join(full_pages)
    # Match statutory sections at line start: e.g. '35. (1) Any police officer...' or '7. Disposal of request.—'
    sec_pattern = re.compile(r"(?m)^(\d{1,3})\.\s+(?=(?:\(\d+\)\s+)?[A-Z\"“\'\(])")
    raw_matches = list(sec_pattern.finditer(complete_content))

    # Filter out false section numbers (> total_sections or out-of-sequence ARRANGEMENT OF SECTIONS repeats)
    max_sec = registry_info.get("total_sections", 600)
    matches = []
    for m in raw_matches:
        num = int(m.group(1))
        if 1 <= num <= max_sec:
            matches.append(m)

    # Deduplicate arrangement-of-sections matches by keeping occurrences from actual body (later occurrence)
    seen_pos_by_num: Dict[int, List[re.Match]] = {}
    for m in matches:
        seen_pos_by_num.setdefault(int(m.group(1)), []).append(m)
    # If Section 1..5 appear both in Arrangement and Act body, skip matches before the final Section 1
    body_start_offset = 0
    if 1 in seen_pos_by_num and len(seen_pos_by_num[1]) >= 2:
        # Look for the Section 1 whose snippet contains 'Short title' or 'may be called'
        for candidate in seen_pos_by_num[1]:
            snippet = complete_content[candidate.start():candidate.start() + 300].lower()
            if "may be called" in snippet:
                body_start_offset = candidate.start()
                break
    matches = [m for m in matches if m.start() >= body_start_offset]

    # Precompute chapter spans
    chapter_spans = [
        (cm.start(), re.sub(r"\s+", " ", cm.group(0)).strip())
        for cm in re.finditer(r"(?m)^CHAPTER\s+[IVXLCDM\d]+(?:\s*\n\s*[A-Z][A-Z\s,\-\(\)]{3,90})?", complete_content)
    ]

    raw_items: List[Dict[str, Any]] = []
    for idx, match in enumerate(matches):
        sec_num = match.group(1)
        sec_int = int(sec_num)
        if allowed_sections is not None and sec_int not in allowed_sections:
            continue

        start_pos = match.start()
        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(complete_content)
        raw_body = re.sub(r"\s+", " ", complete_content[start_pos:end_pos]).strip()
        # Trim trailing CHAPTER heading belonging to next section
        raw_body = re.sub(r"\s*CHAPTER\s+[IVXLCDM\d]+\s+[A-Z\s,\-]+$", "", raw_body).strip()
        if not raw_body:
            continue

        current_chapter = "Statutory Provisions"
        for ch_pos, ch_title in chapter_spans:
            if ch_pos <= start_pos:
                current_chapter = ch_title
            else:
                break

        approx_page = 1
        for p_num, char_offset in reversed(page_offsets):
            if start_pos >= char_offset:
                approx_page = p_num
                break

        # Extract concise title from heading before '—' if present (e.g. RTI) else from first sentence
        heading_match = re.match(r"^\d+\.\s*([^.—]{4,90})[.—]", raw_body)
        sec_heading = heading_match.group(1).strip() if heading_match else f"Section {sec_num}"

        raw_items.append({
            "sec_num": sec_num,
            "sec_int": sec_int,
            "sec_heading": sec_heading,
            "chapter": current_chapter,
            "body": raw_body,
            "page_number": approx_page,
        })

    # Merge tiny consecutive sections (< 150 chars total with header) and split oversized ones (> 2600 chars)
    merged_items: List[Dict[str, Any]] = []
    pending: Optional[Dict[str, Any]] = None
    for item in raw_items:
        header_line = f"{registry_info['title']} ({statute_key} Section {item['sec_num']}):"
        est_len = len(header_line) + 1 + len(item["body"])
        if pending is not None:
            combined_body = pending["body"] + "\n" + item["body"]
            if len(header_line) + 1 + len(combined_body) <= 2500:
                pending["body"] = combined_body
                pending["provs_extra"].append(item["sec_num"])
                if len(header_line) + 1 + len(pending["body"]) >= 165:
                    merged_items.append(pending)
                    pending = None
                continue
            else:
                merged_items.append(pending)
                pending = None

        item["provs_extra"] = []
        if est_len < 165:
            pending = item
        else:
            merged_items.append(item)
    if pending is not None:
        if merged_items and len(merged_items[-1]["body"]) + len(pending["body"]) <= 2500:
            merged_items[-1]["body"] += "\n" + pending["body"]
            merged_items[-1]["provs_extra"].append(pending["sec_num"])
        elif len(pending["body"]) >= 120:
            merged_items.append(pending)

    chunks: List[Dict[str, Any]] = []
    for item in merged_items:
        sec_num = item["sec_num"]
        header_prefix = f"{registry_info['title']} ({statute_key} Section {sec_num}):"
        split_texts = _split_oversized_chunk(header_prefix, item["body"], max_len=2650)

        sec_nums_in_chunk = [sec_num] + list(item.get("provs_extra") or [])
        provs: List[str] = []
        for sn in sec_nums_in_chunk:
            for alias in (
                f"{statute_key} Section {sn}",
                f"{short_code} Section {sn}",
                f"Section {sn} {short_code}",
            ):
                if alias not in provs:
                    provs.append(alias)

        for part_idx, chunk_text in enumerate(split_texts):
            if len(chunk_text) < 150 or len(chunk_text) > 2800:
                continue
            suffix = f"_p{part_idx + 1}" if len(split_texts) > 1 else ""
            chunk_id = f"{statute_key.lower().replace(' ', '_')}_sec_{sec_num.lower()}{suffix}"
            chunks.append({
                "id": chunk_id,
                "article_number": f"{statute_key} Section {sec_num}",
                "title": item["sec_heading"],
                "part": item["chapter"],
                "clause": f"Section {sec_num}" + (f" (Part {part_idx + 1})" if len(split_texts) > 1 else ""),
                "text": chunk_text,
                "source": registry_info["title"],
                "source_type": registry_info.get("source_type", "Statute"),
                "provisions": provs,
                "page_number": item["page_number"],
                "char_count": len(chunk_text),
            })

    print(f"✅ Ingested {len(chunks)} statutory chunks from {pdf_path} ({statute_key})")
    return chunks


# Most-used citizen sections when selective subset is desired for large criminal codes
BNSS_CORE_SECTIONS = (
    set(range(1, 6))       # Preliminary & Definitions
    | set(range(35, 63))   # Arrest of Persons (notice, interrogation, woman search, 24h limit)
    | set(range(63, 94))   # Summons, Warrants, Proclamation, Attachment
    | set(range(125, 148)) # Security for Peace & Maintenance of Wives, Children, Parents
    | set(range(168, 197)) # Preventive Action, Zero FIR Sec 173, Forensics Sec 176, Default Bail Sec 187
    | set(range(223, 227)) # Complaints to Magistrates
    | set(range(395, 400)) # Victim Compensation Scheme Sec 396
    | set(range(478, 497)) # Bail & Bonds (Sec 478, 479, 480, 482 Anticipatory Bail, 483)
)

BNS_CORE_SECTIONS = (
    set(range(1, 14))      # Preliminary & Punishments
    | set(range(34, 45))   # Right of Private Defence of Body and Property
    | set(range(63, 100))  # Offences against Women and Children (rape, deceit Sec 69, stalking Sec 78, cruelty Sec 85)
    | set(range(100, 147)) # Offences affecting Human Body (murder 103, hit-and-run 106, hurt, wrongful restraint 126-127)
    | set(range(303, 335)) # Property: Theft 303, Snatching 304, Extortion 308, Robbery 309, CBT 316, Cheating 318, Mischief 324, Trespass 329
    | set(range(351, 357)) # Criminal Intimidation 351, Insult 352, Public Mischief 353, Defamation 356
)


def merge_statutes_into_corpus(
    corpus_path: str,
    statute_pdfs: Dict[str, Dict[str, Any]],
) -> int:
    """
    Merges newly parsed Bare Act chunks into an existing `constitution_chunks.json`
    while preserving curated Constitution, Precedent, and hand-verified statutory entries.
    """
    with open(corpus_path, "r", encoding="utf-8") as f:
        existing = json.load(f)

    # Preserve non-auto-parsed curated entries + track already-covered (source, section) keys
    kept: List[Dict[str, Any]] = []
    covered_keys = set()
    for c in existing:
        if c.get("_auto_bare_act"):
            continue
        kept.append(c)
        src = c.get("source", "")
        for p in c.get("provisions") or [c.get("article_number", "")]:
            m = re.search(r"\bSection\s+(\d+[A-Z]?)\b", p, re.I)
            if m and src:
                covered_keys.add((src, m.group(1)))

    seen_ids = {c["id"] for c in kept}
    added = 0
    for statute_key, cfg in statute_pdfs.items():
        pdf_path = cfg["pdf"]
        if not os.path.exists(pdf_path):
            print(f"⚠️ Skipping {statute_key}: {pdf_path} not found")
            continue
        parsed = parse_statute_pdf(
            pdf_path=pdf_path,
            statute_key=statute_key,
            allowed_sections=cfg.get("allowed_sections"),
            stop_before_markers=cfg.get("stop_before_markers"),
            start_page=cfg.get("start_page", 0),
        )
        src_title = OFFICIAL_STATUTE_REGISTRY[statute_key]["title"]
        for ch in parsed:
            sec_m = re.search(r"Section\s+(\d+[A-Z]?)\b", ch["article_number"])
            sec_num = sec_m.group(1) if sec_m else ""
            if (src_title, sec_num) in covered_keys:
                continue
            if ch["id"] in seen_ids:
                continue
            ch["_auto_bare_act"] = True
            seen_ids.add(ch["id"])
            kept.append(ch)
            added += 1

    with open(corpus_path, "w", encoding="utf-8") as f:
        json.dump(kept, f, indent=2, ensure_ascii=False)
    print(f"✅ Merged +{added} Bare Act chunks into {corpus_path} (total={len(kept)} chunks).")
    return added


def main():
    parser = argparse.ArgumentParser(description="Automated Bare Act Statutory PDF Ingestion Pipeline")
    parser.add_argument("--pdf", type=str, help="Path to raw official Bare Act PDF")
    parser.add_argument("--statute", type=str, default="BNSS 2023", choices=list(OFFICIAL_STATUTE_REGISTRY.keys()))
    parser.add_argument("--out", type=str, default="data/statute_chunks_parsed.json")
    parser.add_argument("--list-sources", action="store_true", help="List registered Central Acts and India Code gazette sources")
    parser.add_argument("--merge-defaults", action="store_true", help="Merge downloaded /tmp Bare Acts into data/constitution_chunks.json")

    args = parser.parse_args()

    if args.list_sources:
        print("\n🏛️ Official India Code Gazette Registry:")
        print("=" * 65)
        for k, v in OFFICIAL_STATUTE_REGISTRY.items():
            print(f" • {k:<12} | {v['title']} ({v.get('total_sections', 'N/A')} Sections)")
            print(f"   URL: {v['source_url']}")
        print("=" * 65)
        return

    if args.merge_defaults:
        corpus_path = os.path.join(os.path.dirname(__file__), "data", "constitution_chunks.json")
        merge_statutes_into_corpus(
            corpus_path,
            {
                "CPA 2019": {"pdf": "/tmp/cpa_2019.pdf"},
                "RTI 2005": {"pdf": "/tmp/rti_2005.pdf", "start_page": 5, "stop_before_markers": ["THE FIRST SCHEDULE"]},
                "BNSS 2023": {
                    "pdf": "/tmp/bnss_2023.pdf",
                    "allowed_sections": BNSS_CORE_SECTIONS,
                    "stop_before_markers": ["THE FIRST SCHEDULE"],
                },
                "BNS 2023": {
                    "pdf": "/tmp/bns_2023.pdf",
                    "allowed_sections": BNS_CORE_SECTIONS,
                },
            },
        )
        return

    if not args.pdf:
        print("ℹ️ Automated Statutory Ingestion Pipeline ready.")
        print("Run with --list-sources, --merge-defaults, or --pdf <file.pdf>.")
        return

    chunks = parse_statute_pdf(args.pdf, args.statute)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(chunks, f, indent=2, ensure_ascii=False)
    print(f"💾 Saved parsed statutory chunks to: {args.out}")


if __name__ == "__main__":
    main()
