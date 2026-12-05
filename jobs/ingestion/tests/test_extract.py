from src.extract import chunk, niche_tags, split_title, to_card


def test_split_show_hn_title():
    assert split_title("Show HN: Acme – invoices for plumbers") == ("Acme", "invoices for plumbers")
    assert split_title("Launch HN: Tandem (YC W24) - AI scribe for clinics") == ("Tandem", "AI scribe for clinics")
    assert split_title("Show HN: I built a thing that turns lecture notes into quizzes")[0] == "I built a thing that"


def test_hn_product_card_fields():
    card = to_card({"source": "hackernews", "external_id": "1", "kind": "product",
                    "url": "https://news.ycombinator.com/item?id=1",
                    "title": "Show HN: QuizGen – flashcards from lecture notes for students",
                    "text": "Students waste hours making flashcards manually. QuizGen does it in seconds.",
                    "metadata": {"points": 40}})
    assert card["id"].startswith("card_") and len(card["id"]) == 15
    assert card["name"] == "QuizGen"
    assert card["customer"] == "students"
    assert "education" in card["niche_tags"]
    assert "waste hours" in card["problem"]
    assert card["stage"] == "launched"


def test_yc_card_uses_one_liner_and_industry():
    card = to_card({"source": "yc", "external_id": "7", "kind": "product", "url": "https://ycombinator.com/c/a",
                    "title": "Acme", "text": "Payroll for clinics\nLong text.",
                    "metadata": {"one_liner": "Payroll for clinics", "industry": "Healthcare", "stage": "acquired"}})
    assert card["summary"] == "Payroll for clinics"
    assert card["stage"] == "acquired"
    assert "health" in card["niche_tags"]


def test_unknown_niche_falls_back_to_other():
    assert niche_tags("zzz qqq", []) == ["other"]


def test_chunks_keep_card_id_and_cover_text():
    card = {"id": "card_abc", "name": "X", "text": " ".join(f"Sentence number {i} is here." for i in range(200))}
    parts = chunk(card, size=500, overlap=100)
    assert len(parts) > 3
    assert all(p["chunk_id"] == f"card_abc#c{p['idx']}" and p["card_id"] == "card_abc" for p in parts)
    assert "Sentence number 199" in parts[-1]["text"]
    assert all(len(p["text"]) <= 600 for p in parts)


def test_html_entities_and_tags_are_cleaned():
    from src.extract import clean

    assert clean("I&#x27;d pay <i>for</i> this&nbsp;tool") == "I'd pay for this tool"
    assert "&#x27;" not in clean("it&#x27;s")


def test_topic_complaint_summary_is_the_sentence_that_asks():
    card = to_card({"source": "hackernews", "external_id": "5", "kind": "complaint", "url": "u", "title": "invoice: x",
                    "text": "Just signed up. Chasing invoices is slow. I wish there was an app that did it.",
                    "metadata": {"topic": "invoice"}})
    assert card["summary"] == "I wish there was an app that did it."
    assert card["metadata"]["topic"] == "invoice"
