"""Unit tests for critical news catalyst classification and caching."""

from pathlib import Path

from screener.news import classify_headline, load_news_cache, save_news_cache


def test_classify_headline_catalysts():
    assert classify_headline("Biocon receives USFDA approval for biosimilar drug")[0] == "Regulatory / FDA"
    assert classify_headline("Sun Pharma Q3 net profit jumps 22% YoY")[0] == "Earnings / Results"
    assert classify_headline("L&T bags Rs 5,000 crore order win in Middle East")[0] == "Deal / Order / M&A"
    assert classify_headline("Jefferies upgrades Biocon with target price Rs 500")[0] == "Brokerage / Rating"
    assert classify_headline("Company opens new office in Bengaluru")[0] == "General"


def test_save_and_load_news_cache(tmp_path: Path):
    cache_file = tmp_path / "news_briefs.json"
    sample = {
        "BIOCON": {
            "symbol": "BIOCON",
            "top_tags": ["Regulatory / FDA"],
            "summary": "Key catalyst test.",
            "items": [{"title": "USFDA nod", "source": "ET", "link": "https://example.com", "age": "1d ago", "tag": "Regulatory / FDA", "priority": 5}],
        }
    }
    save_news_cache(sample, cache_path=cache_file)
    loaded = load_news_cache(cache_path=cache_file)
    assert "BIOCON" in loaded
    assert loaded["BIOCON"]["top_tags"] == ["Regulatory / FDA"]
