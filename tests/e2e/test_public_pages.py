import os
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000")

PUBLIC_ROUTES = [
    "/", "/about", "/services", "/how-we-work", "/present-future",
    "/job-requirements", "/contact", "/careers", "/apply", "/privacy",
    "/robots.txt", "/sitemap.xml",
]


def public_url(path):
    parsed = urlsplit(BASE_URL)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("PUBLIC_BASE_URL must be an absolute http(s) URL without credentials.")
    return urljoin(BASE_URL.rstrip("/") + "/", path.lstrip("/"))




@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(headless=True)
        yield instance
        instance.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    current = context.new_page()
    yield current
    context.close()


@pytest.mark.parametrize("path", PUBLIC_ROUTES)
def test_public_routes_load_successfully(page, path):
    response = page.goto(public_url(path), wait_until="domcontentloaded")
    assert response is not None
    assert response.status == 200
    if path == "/robots.txt":
        sitemap_directives = [
            line.split(":", 1)[1].strip()
            for line in page.locator("body").inner_text().splitlines()
            if line.lower().startswith("sitemap:")
        ]
        assert len(sitemap_directives) == 1
        sitemap_url = urlsplit(sitemap_directives[0])
        assert (sitemap_url.scheme, sitemap_url.netloc, sitemap_url.path) == (
            "https", "techtalentusa.com", "/sitemap.xml"
        )
    if path == "/sitemap.xml":
        sitemap_root = ET.fromstring(page.locator("body").inner_text())
        sitemap_locations = {
            (parsed.scheme, parsed.netloc, parsed.path)
            for node in sitemap_root.iter()
            if node.tag.endswith("loc") and node.text
            for parsed in [urlsplit(node.text)]
        }
        assert ("https", "techtalentusa.com", "/") in sitemap_locations


def test_homepage_navigation_has_named_links(page):
    page.goto(public_url("/"), wait_until="domcontentloaded")
    navigation = page.locator("nav#site-nav")
    assert navigation.is_visible()
    for label in ("Home", "About", "Career Areas", "See How We Work", "Job Requirements", "Submit Profile"):
        assert navigation.get_by_role("link", name=label).count() == 1


def test_homepage_has_one_primary_heading_and_canonical_url(page):
    page.goto(public_url("/"), wait_until="domcontentloaded")
    assert page.locator("h1").count() == 1
    canonical = page.locator('link[rel="canonical"]')
    assert canonical.count() == 1
    canonical_url = urlsplit(canonical.get_attribute("href") or "")
    assert (canonical_url.scheme, canonical_url.netloc, canonical_url.path) == (
        "https", "techtalentusa.com", "/"
    )


def test_recruiter_sign_in_fields_have_programmatic_labels(page):
    page.goto(public_url("/recruiterworkspace"), wait_until="domcontentloaded")
    form = page.locator("#login")
    assert form.is_visible()
    assert form.locator("label").count() >= 2
    assert form.locator('input[name="email"]').count() == 1
    assert form.locator('input[name="password"]').count() == 1
    assert form.locator('input[name="email"]').evaluate(
        "(el) => !!el.labels && el.labels.length > 0"
    )
    assert form.locator('input[name="password"]').evaluate(
        "(el) => !!el.labels && el.labels.length > 0"
    )


def test_sensitive_candidate_pages_are_marked_noindex(page):
    for path in ("/application", "/candidate-details", "/candidate-report"):
        response = page.goto(public_url(path), wait_until="domcontentloaded")
        assert response is not None and response.status == 200
        assert "noindex" in response.headers.get("x-robots-tag", "").lower()


@pytest.mark.parametrize("width,height", [(390, 844), (768, 1024), (1440, 900)])
def test_homepage_has_no_horizontal_overflow(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(public_url("/"), wait_until="domcontentloaded")
    dimensions = page.evaluate(
        "() => ({viewport: document.documentElement.clientWidth, content: document.documentElement.scrollWidth})"
    )
    assert dimensions["content"] <= dimensions["viewport"] + 1, dimensions


def test_visible_buttons_have_accessible_names(page):
    page.goto(public_url("/"), wait_until="domcontentloaded")
    unnamed = page.locator("button:visible").evaluate_all(
        """buttons => buttons.filter(button => {
            const label = button.getAttribute('aria-label') ||
                button.getAttribute('title') || button.innerText.trim();
            return !label;
        }).map(button => button.outerHTML.slice(0, 180))"""
    )
    assert unnamed == []
