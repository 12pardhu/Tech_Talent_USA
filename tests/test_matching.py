from matching import score_resume


def test_exact_skill_match_includes_evidence():
    result = score_resume(
        "Built Python APIs using FastAPI and PostgreSQL in production.",
        ["Python", "FastAPI", "Java"],
    )
    assert result["score"] == 67
    assert result["matched"] == 2
    assert result["not_identified"] == 1
    assert result["skills"][0]["status"] == "Matched"
    assert result["skills"][0]["evidence"]


def test_partial_skill_is_not_reported_as_fully_matched():
    result = score_resume("Experience with Azure cloud deployments.", ["Azure Kubernetes"])
    assert result["skills"][0]["status"] == "Partially matched"
    assert result["score"] == 50


def test_missing_skill_is_not_asserted_absent():
    result = score_resume("Built web applications.", ["Java"])
    assert result["skills"][0]["status"] == "Not identified"
    assert "not proof" in " ".join(result["limitations"])


def test_common_technology_aliases_are_recognized():
    result = score_resume(
        "Built services with JS, NodeJS, Postgres and K8s.",
        ["JavaScript", "Node.js", "PostgreSQL", "Kubernetes"],
    )
    assert result["score"] == 100
    assert all(item["status"] == "Matched" for item in result["skills"])


def test_jd_skill_suggestions_only_include_recognized_terms():
    from matching import suggest_jd_skills
    skills = suggest_jd_skills("Seeking Python, FastAPI, PostgreSQL and AWS experience.")
    assert skills == ["Python", "PostgreSQL", "AWS", "FastAPI"]



def test_punctuation_variants_are_matched():
    result = score_resume(
        "Built CI/CD pipelines and deployed Node JS services.",
        ["CI/CD", "Node.js", "Kubernetes"],
    )
    assert result["score"] == 67
    assert [item["status"] for item in result["skills"]] == [
        "Matched", "Matched", "Not identified"
    ]


def test_same_job_produces_candidate_specific_scores():
    required = ["Python", "FastAPI", "PostgreSQL", "Kubernetes"]
    strong = score_resume("Python FastAPI PostgreSQL Kubernetes", required)
    partial = score_resume("Python FastAPI", required)
    weak = score_resume("Java and Spring Boot", required)
    assert strong["score"] == 100
    assert partial["score"] == 50
    assert weak["score"] == 0
