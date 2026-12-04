"""Deterministic, explainable baseline resume parser and JD matcher.

This is a keyword/evidence baseline, not an LLM or semantic AI system.
A missing keyword is reported as "Not identified", never as proof of no skill.
"""
from __future__ import annotations

import re
from pathlib import Path

MAX_TEXT_CHARS = 200_000


def extract_resume_text(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        import fitz
        with fitz.open(stream=data, filetype="pdf") as doc:
            text = "\n".join(page.get_text("text") for page in doc)
    elif suffix == ".docx":
        from docx import Document
        import io
        document = Document(io.BytesIO(data))
        parts = [p.text for p in document.paragraphs if p.text]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        text = "\n".join(parts)
    else:
        raise ValueError("Only PDF and DOCX resumes are supported.")
    return re.sub(r"[ \t]+", " ", text).strip()[:MAX_TEXT_CHARS]


def _terms(value: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9+#.]+", value.lower())


def score_resume(resume_text: str, required_skills: list[str]) -> dict:
    text = resume_text.lower()
    results = []
    matched = 0
    partial = 0
    for skill in required_skills:
        skill_clean = skill.strip()
        if not skill_clean:
            continue
        normalized = " ".join(_terms(skill_clean))
        if not normalized:
            continue
        escaped = re.escape(normalized).replace(r"\ ", r"\s+")
        match = re.search(r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])", text)
        if match:
            matched += 1
            start, end = match.span()
            evidence = resume_text[max(0, start - 90):min(len(resume_text), end + 90)].replace("\n", " ")
            results.append({"skill": skill_clean, "status": "Matched", "evidence": evidence.strip()})
        else:
            # Conservative partial detection: all significant tokens appear somewhere.
            tokens = [t for t in _terms(skill_clean) if len(t) > 2]
            present = [t for t in tokens if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text)]
            if tokens and present and len(present) / len(tokens) >= 0.5:
                partial += 1
                results.append({"skill": skill_clean, "status": "Partially matched",
                                "evidence": "Some terms appear in the resume; manual review is needed."})
            else:
                results.append({"skill": skill_clean, "status": "Not identified",
                                "evidence": None})
    total = len(results)
    score = round(((matched + partial * 0.5) / total) * 100) if total else 0
    return {
        "engine": "deterministic-keyword-v1",
        "score": score,
        "matched": matched,
        "partially_matched": partial,
        "not_identified": total - matched - partial,
        "skills": results,
        "limitations": [
            "This is a keyword-based baseline, not semantic AI matching.",
            "A skill not identified in the resume is not proof that the candidate lacks it.",
            "The score is advisory and must not be used for automatic rejection or hiring."
        ]
    }
