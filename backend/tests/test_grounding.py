"""Every case here is something the model really did, or a trap found on a real site."""
import pytest

from app.extraction.grounding import find_linkedin, ground_evidence, ground_leadership
from app.schemas.company import EvidenceSnippet, LLMLeader


def check(name, role, pages, snippets=()):
    return ground_leadership([LLMLeader(name=name, role=role)], "acme.com", "Acme", pages, list(snippets))


def test_founder_on_about_page_is_accepted_with_a_verbatim_quote(make_page):
    text = "Acme started when Jane Doe, Acme's CEO and co-founder, built a rocket."
    result = check("Jane Doe", "CEO & co-founder", [make_page(text)])
    assert result.accepted[0].source == "first_party"
    assert result.accepted[0].source_url == "https://acme.com/about"
    assert result.evidence[0].snippet in text


def test_plural_founders_supports_founder(make_page):
    text = "The three founders still lead the company (Jane Doe, John Roe and Ann Poe)."
    assert check("John Roe", "Co-founder", [make_page(text)]).accepted


def test_invented_person_is_rejected(make_page):
    assert "not found" in check("Max Fake", "CEO", [make_page("Acme builds rockets.")]).rejected[0].reason


def test_unsupported_part_of_a_title_is_dropped(make_page):
    assert check("Jane Doe", "Founder & CTO", [make_page("Jane Doe, Founder")]).accepted[0].role == "Founder"


def test_cto_is_not_found_inside_director(make_page):
    assert check("Jane Doe", "CTO", [make_page("Jane Doe, Director of Sales")]).accepted == []


def test_role_is_cleaned_and_junior_roles_are_rejected(make_page):
    page = make_page("Jane Doe Founder & CEO @ Acme Ann Poe Product Manager @ Acme Bob Roe Head of Product @ Acme")
    assert check("Jane Doe", "Founder & CEO @ Acme", [page]).accepted[0].role == "Founder & CEO"
    assert check("Bob Roe", "Head of Product", [page]).accepted
    assert "not a leadership role" in check("Ann Poe", "Product Manager", [page]).rejected[0].reason


def test_customer_quote_is_rejected(make_page):
    page = make_page("Acme cut our costs in half. Jason Mitura VP of Software", "homepage", "https://acme.com")
    assert "customer quote" in check("Jason Mitura", "VP of Software", [page]).rejected[0].reason


def test_neighbouring_speaker_from_another_company_is_rejected(make_page):
    page = make_page("Jane Doe Founder & CEO @ Acme Harrison Chase Co-Founder & CEO @ Langchain", "search_result")
    assert check("Jane Doe", "Founder & CEO", [page]).accepted
    assert check("Harrison Chase", "CEO", [page]).accepted == []


def test_investor_list_is_rejected_even_on_the_company_page(make_page):
    page = make_page("Individual investors Guillermo Rauch Vercel Founder Tom Smith GitHub CTO")
    assert "investor" in check("Guillermo Rauch", "Founder", [page]).rejected[0].reason


def _snippet(host, text="Acme leadership: Jane Doe, CEO"):
    return {"url": f"https://{host}/x", "title": "", "content": text}


def test_one_external_source_is_not_enough():
    assert "needs two" in check("Jane Doe", "CEO", [], [_snippet("a.com")]).rejected[0].reason


def test_two_pages_of_one_site_count_once():
    assert check("Jane Doe", "CEO", [], [_snippet("www.a.com"), _snippet("uk.a.com")]).accepted == []


def test_two_independent_sources_are_accepted_and_labelled():
    member = check("Jane Doe", "CEO", [], [_snippet("a.com"), _snippet("b.com")]).accepted[0]
    assert member.source == "external_search" and member.corroborating_urls == ["https://b.com/x"]


def test_linkedin_needs_matching_person_and_company():
    def result(text):
        return [{"url": "https://www.linkedin.com/in/jdoe", "title": "", "content": text}]

    assert find_linkedin("Jane Doe", "acme", [], result("# Jane Doe CEO at Acme")) == "https://www.linkedin.com/in/jdoe"
    assert find_linkedin("Jane Doe", "acme", [], result("# Jane Doe CEO at Other")) is None
    assert find_linkedin("Jane Doe", "acme", [], result("# John Roe, works with Jane Doe at Acme")) is None


def test_linkedin_url_spelling_the_full_name_identifies_the_person():
    def result(url, text="# Jane D Founder at Acme"):
        return find_linkedin("Jane Doe", "acme", [], [{"url": url, "title": url, "content": text}])

    assert result("https://www.linkedin.com/in/janedoe") == "https://www.linkedin.com/in/janedoe"
    assert result("https://www.linkedin.com/in/jane-doe-46179937") == "https://www.linkedin.com/in/jane-doe-46179937"
    assert result("https://www.linkedin.com/in/janet-doe") is None
    assert result("https://www.linkedin.com/in/janedoe", "# Jane D Student at Elsewhere") is None


def test_altered_quotes_are_dropped_and_wrong_urls_corrected(make_page):
    page = make_page("Acme builds rockets for space agencies.")
    kept = ground_evidence([
        EvidenceSnippet(field="overview", snippet="builds rockets for space agencies", source_url="https://acme.com/wrong"),
        EvidenceSnippet(field="overview", snippet="builds submarines", source_url="https://acme.com/about"),
    ], [page])
    assert [(e.snippet, e.source_url) for e in kept] == [("builds rockets for space agencies", "https://acme.com/about")]


@pytest.mark.parametrize(("role", "on_page"), [
    ("CISO", "Chief Information Security Officer"), ("Chief Information Security Officer", "CISO"),
    ("CIO", "CIO"), ("CHRO", "CHRO"), ("General Counsel", "General Counsel"),
])
def test_every_executive_title_counts_as_leadership(make_page, role, on_page):
    assert [p.name for p in check("Jane Doe", role, [make_page(f"Jane Doe, {on_page}")]).accepted] == ["Jane Doe"]
