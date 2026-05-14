from unittest.mock import patch
import sources


# ── fetch_all deduplication ────────────────────────────────────────────────────

def test_fetch_all_deduplicates_by_url():
    hn_item  = {"title": "Story A",       "url": "https://ex.com/a", "snippet": "", "source": "hackernews", "score": 100}
    rss_item = {"title": "Story A (RSS)", "url": "https://ex.com/a", "snippet": "", "source": "rss:Test",   "score": 0}
    unique   = {"title": "Story B",       "url": "https://ex.com/b", "snippet": "", "source": "hackernews", "score": 50}

    with patch("sources.fetch_hackernews", return_value=[hn_item, unique]), \
         patch("sources.fetch_rss", return_value=[rss_item]):
        result = sources.fetch_all()

    urls = [i["url"] for i in result]
    assert urls.count("https://ex.com/a") == 1
    assert "https://ex.com/b" in urls


def test_fetch_all_skips_tavily_when_no_key():
    with patch("sources.fetch_hackernews", return_value=[]), \
         patch("sources.fetch_rss", return_value=[]), \
         patch("sources.fetch_tavily") as mock_tavily:
        sources.fetch_all(tavily_api_key=None, watch_topics=["AI agents"])

    mock_tavily.assert_not_called()


# ── fetch_tavily ───────────────────────────────────────────────────────────────

def test_fetch_tavily_returns_empty_when_no_api_key():
    result = sources.fetch_tavily(topics=["AI agents"], api_key="")
    assert result == []
