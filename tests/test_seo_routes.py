from fastapi.testclient import TestClient


def test_public_seo_routes_exclude_private_recruiter_pages(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setattr(recruitment, "RECRUITMENT_DATABASE_URL", None)
    monkeypatch.setattr(recruitment, "TOKEN_PEPPER", "seo-test-pepper-value-0123456789abcdef")

    with TestClient(main.app) as client:
        robots = client.get("/robots.txt")
        assert robots.status_code == 200
        assert "Sitemap: https://techtalentusa.com/sitemap.xml" in robots.text
        assert "Disallow: /api/" in robots.text
        assert "Disallow: /recruiterworkspace" in robots.text

        sitemap = client.get("/sitemap.xml")
        assert sitemap.status_code == 200
        assert "application/xml" in sitemap.headers["content-type"]
        assert "https://techtalentusa.com/" in sitemap.text
        assert "https://techtalentusa.com/job-requirements" in sitemap.text
        assert "https://techtalentusa.com/privacy" in sitemap.text
        assert "/recruiterworkspace" not in sitemap.text
        assert "/candidate-report" not in sitemap.text
