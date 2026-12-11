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
    pages = ["/", "/about", "/services", "/how-we-work", "/present-future"]
    with TestClient(main.app) as client:
        for path in pages:
            response = client.get(path)
            assert response.status_code == 200, path
            html = response.text
            nav_start = html.index('<nav id="site-nav"')
            nav_end = html.index("</nav>", nav_start) + len("</nav>")
            nav_html = html[nav_start:nav_end]
            actual = []
            import re
            for label, href in re.findall(
                r'<a\\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                nav_html,
                flags=re.DOTALL,
            ):
                clean_label = re.sub(r"<[^>]+>", "", label).strip()
                clean_href = re.sub(r"<[^>]+>", "", href).strip()
                actual.append((clean_href, clean_label))
            expected = [(href, label) for label, href in EXPECTED_PUBLIC_NAV]
            assert actual == expected, f"{path}: {actual}"
            assert "Job Requirements" not in nav_html
