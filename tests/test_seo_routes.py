import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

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
        robots_lines = set(robots.text.splitlines())
        assert "Sitemap: https://techtalentusa.com/sitemap.xml" in robots_lines
        assert "Disallow: /api/" in robots_lines
        assert "Disallow: /recruiterworkspace" in robots_lines

        sitemap = client.get("/sitemap.xml")
        assert sitemap.status_code == 200
        assert "application/xml" in sitemap.headers["content-type"]
        sitemap_root = ET.fromstring(sitemap.text)
        sitemap_urls = {node.text for node in sitemap_root.iter() if node.tag.endswith("loc")}
        assert {
            "https://techtalentusa.com/",
            "https://techtalentusa.com/job-requirements",
            "https://techtalentusa.com/privacy",\n            "https://techtalentusa.com/staffing-request",
        }.issubset(sitemap_urls)
        sitemap_paths = {urlsplit(url).path for url in sitemap_urls}
        assert sitemap_paths.isdisjoint({"/recruiterworkspace", "/candidate-report"})
