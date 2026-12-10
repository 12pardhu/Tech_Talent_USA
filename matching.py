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


ALIASES = {
    "javascript": {"javascript", "js", "ecmascript"},
    "typescript": {"typescript", "ts"},
    "node.js": {"node.js", "nodejs", "node"},
    "postgresql": {"postgresql", "postgres", "psql"},
    "kubernetes": {"kubernetes", "k8s"},
    "amazon web services": {"amazon web services", "aws"},
    "aws": {"amazon web services", "aws"},
    "google cloud platform": {"google cloud platform", "gcp"},
    "gcp": {"google cloud platform", "gcp"},
    "machine learning": {"machine learning", "ml"},
    "artificial intelligence": {"artificial intelligence", "ai"},
    "c#": {"c#", "c sharp"},
    "c++": {"c++", "cpp"},
    "scikit-learn": {"scikit-learn", "sklearn"},
    "sql server": {"sql server", "microsoft sql server", "mssql"},
    "rest api": {"rest api", "restful api"},
    "ci/cd": {"ci/cd", "continuous integration", "continuous delivery"},
}


def _variants(skill: str) -> list[str]:
    normalized = skill.strip().lower()
    group = ALIASES.get(normalized)
    if group:
        return sorted(group, key=len, reverse=True)
    for values in ALIASES.values():
        if normalized in values:
            return sorted(values, key=len, reverse=True)
    return [normalized]


def _find_phrase(text: str, phrase: str):
    normalized = " ".join(_terms(phrase))
    if not normalized:
        return None
    # Skill names often use punctuation interchangeably (CI/CD vs CI CD,
    # Node.js vs Node JS). Match the original text with flexible separators
    # while retaining word boundaries so short terms do not match substrings.
    parts = normalized.split()
    escaped = r"[\\W_]+".join(re.escape(part) for part in parts)
    return re.search(r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])", text)



JD_SKILL_CATALOG = [
    "Python", "Java", "JavaScript", "TypeScript", "Node.js", "React", "Angular", "Vue",
    "C#", "C++", ".NET", "SQL", "PostgreSQL", "MySQL", "MongoDB", "Snowflake",
    "Databricks", "Apache Spark", "Kafka", "AWS", "Azure", "Google Cloud Platform",
    "Docker", "Kubernetes", "Terraform", "Jenkins", "Git", "REST API", "FastAPI",
    "Django", "Flask", "Spring Boot", "Microservices", "Machine Learning",
    "Deep Learning", "NLP", "Generative AI", "LLM", "RAG", "PyTorch", "TensorFlow",
    "scikit-learn", "Power BI", "Tableau", "Excel"
]


def suggest_jd_skills(jd_text: str) -> list[str]:
    """Suggest known technologies explicitly mentioned in JD text for recruiter review."""
    text = jd_text.lower()
    suggestions = []
    for skill in JD_SKILL_CATALOG:
        variants = _variants(skill)
        if any(_find_phrase(text, variant) for variant in variants):
            suggestions.append(skill)
    return suggestions

def score_resume(resume_text: str, required_skills: list[str]) -> dict:
    text = resume_text.lower()
    results = []
    matched = 0
    partial = 0
    for skill in required_skills:
        skill_clean = skill.strip()
        if not skill_clean:
            continue
        found = None
        found_variant = None
        for variant in _variants(skill_clean):
            found = _find_phrase(text, variant)
            if found:
                found_variant = variant
                break
        if found:
            matched += 1
            start, end = found.span()
            evidence = resume_text[max(0, start - 90):min(len(resume_text), end + 90)].replace("\n", " ")
            results.append({"skill": skill_clean, "status": "Matched",
                            "matched_as": found_variant, "evidence": evidence.strip()})
        else:
            tokens = [t for t in _terms(skill_clean) if len(t) > 2]
            present = [t for t in tokens if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text)]
            if tokens and present and len(present) / len(tokens) >= 0.5:
                partial += 1
                results.append({"skill": skill_clean, "status": "Partially matched",
                                "matched_terms": present,
                                "evidence": "Some terms appear in the resume; manual review is needed."})
            else:
                results.append({"skill": skill_clean, "status": "Not identified", "evidence": None})
    total = len(results)
    score = round(((matched + partial * 0.5) / total) * 100) if total else 0
    return {
        "engine": "explainable-keyword-alias-v2",
        "score": score,
        "score_label": "Required-skill coverage (advisory)",
        "matched": matched,
        "partially_matched": partial,
        "not_identified": total - matched - partial,
        "skills": results,
        "limitations": [
            "This is an explainable keyword and synonym matcher, not a semantic AI model.",
            "A skill not identified in the resume is not proof that the candidate lacks it.",
            "The score measures listed-skill coverage only; it does not verify years of experience, project depth, or actual proficiency.",
            "The score is advisory and must not be used for automatic rejection or hiring."
        ]
    }
