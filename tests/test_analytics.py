"""Tests for the Analytics coming soon page and its navbar link."""

import pytest

from htmltree import by_class, parse, text_of


def analytics_links(response):
    """Return the navbar links to the Analytics page."""
    nav = by_class(parse(response), "nav-links")[0]
    return [link for link in nav.iter("a") if link.get("href") == "/analytics"]


def test_signed_out_visitor_is_redirected_to_login(client):
    response = client.get("/analytics")

    assert response.status_code == 302
    assert response.location == "/login"


def test_visitor_is_redirected_after_signing_out(auth_client):
    auth_client.get("/logout")

    assert auth_client.get("/analytics").location == "/login"


def test_signed_in_user_sees_coming_soon_page(auth_client):
    response = auth_client.get("/analytics")

    assert response.status_code == 200
    page = parse(response)
    assert text_of(page.find(".//h1")) == "Advanced Analytics"
    assert text_of(by_class(page, "an-badge")[0]) == "Coming soon"


@pytest.mark.parametrize("url", ["/", "/login", "/register", "/terms", "/privacy"])
def test_navbar_hides_analytics_when_signed_out(client, url):
    response = client.get(url)

    assert response.status_code == 200
    assert analytics_links(response) == []


@pytest.mark.parametrize("url", ["/profile", "/terms", "/privacy"])
def test_navbar_shows_analytics_without_highlight_on_other_pages(auth_client, url):
    [link] = analytics_links(auth_client.get(url))

    assert text_of(link) == "Analytics"
    assert "aria-current" not in link.attrib


def test_navbar_highlights_analytics_on_its_own_page(auth_client):
    [link] = analytics_links(auth_client.get("/analytics"))

    assert link.get("aria-current") == "page"
