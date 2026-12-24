from app.crawler.content import clean_html_to_text, company_emails, looks_like_bot_block, passages_about_people

HTML = """
<html><head><title>Acme</title><script>var token = "script@acme.com"</script></head><body>
<nav>Navigation noise</nav>
<h1>We build rockets</h1><p>For space agencies.</p>
<blockquote>Acme changed our life. Jane Roe, CTO</blockquote>
<a href="https://www.linkedin.com/in/jdoe?trk=x">Jane Doe</a>
<footer>Write to <a href="mailto:Info%40acme.com?subject=Hi">us</a> or sales@acme.com. <a href="mailto:x@gmail.com">x</a></footer>
</body></html>
"""


def test_cleaning_keeps_content_and_drops_boilerplate():
    page = clean_html_to_text(HTML, "https://acme.com", 5000)
    assert "## We build rockets\nFor space agencies." in page.text
    assert "[QUOTE]" in page.text
    assert "Navigation noise" not in page.text and "<" not in page.text and "token" not in page.text


def test_contact_details_survive_footer_removal():
    page = clean_html_to_text(HTML, "https://acme.com", 10)  # truncation must not lose them either
    assert page.emails_found == ["info@acme.com", "sales@acme.com", "x@gmail.com"]
    assert page.linkedin_profiles == [("Jane Doe", "https://www.linkedin.com/in/jdoe")]
    assert set(company_emails([page], "acme.com")) == {"info@acme.com", "sales@acme.com"}


def test_lookalike_domains_do_not_count_as_company_email(make_page):
    page = make_page("", emails_found=["a@notacme.com", "b@acme.com.evil.io", "c@mail.acme.com"])
    assert list(company_emails([page], "acme.com")) == ["c@mail.acme.com"]


def test_bot_block_detection():
    assert looks_like_bot_block("", 403)
    assert not looks_like_bot_block("<html><body>" + "Welcome to Acme. " * 200 + "</body></html>", 200)


def test_passages_keep_only_text_around_titles():
    text = "x " * 1000 + "Paul Smith, CEO of Acme " + "y " * 1000
    result = passages_about_people(text, 4000)
    assert "Paul Smith, CEO of Acme" in result and len(result) < 500
