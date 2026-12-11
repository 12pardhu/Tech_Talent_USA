from fastapi.testclient import TestClient

import main


EXPECTED_PUBLIC_NAV = [
    ("Home", "/"),
    ("About", "/about"),
    ("Career Areas", "/services"),
    ("See How We Work", "/how-we-work"),
    ("Present Future", "/present-future"),
    ("Submit Profile", "/contact"),
]


def test_public_navigation_matches_approved_site_map():
    pages = ["/", "/about", "/services", "/how-we-work", "/present-future", "/privacy", "/staffing-request"]
    with TestClient(main.app) as client:
        for path in pages:
            response = client.get(path)
            assert response.status_code == 200, path
            html = response.text
            nav_start = html.index('<nav id="site-nav"')
            nav_end = html.index("</nav>", nav_start) + len("</nav>")
            nav_html = html[nav_start:nav_end]
            import re
            actual = []
            for href, label in re.findall(
                r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                nav_html,
                flags=re.DOTALL,
            ):
                label = re.sub(r'<span aria-hidden="true">.*?</span>', "", label, flags=re.DOTALL)
                clean_label = re.sub(r"<[^>]+>", "", label).strip()
                actual.append((clean_label, href))
            assert actual == EXPECTED_PUBLIC_NAV, f"{path}: {actual}"
            assert "Job Requirements" not in nav_html
            if path == "/staffing-request":
                assert 'id="staffing-request-form"' in html
