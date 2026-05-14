from unittest.mock import patch, MagicMock
import pytest
import agent


# ── parse_drafts ───────────────────────────────────────────────────────────────

def test_parse_drafts_standard_format():
    text = "LINKEDIN:\nHere is my LinkedIn post.\n\nTWITTER:\nSharp tweet here."
    result = agent.parse_drafts(text)
    assert result["linkedin"] == "Here is my LinkedIn post."
    assert result["twitter"] == "Sharp tweet here."


def test_parse_drafts_fallback_when_markers_missing():
    text = "Some unstructured response without markers."
    result = agent.parse_drafts(text)
    assert result["linkedin"] == "Some unstructured response without markers."
    assert result["twitter"] == ""


# ── build_email_html ───────────────────────────────────────────────────────────

def test_build_email_html_contains_title_and_drafts():
    items = [{
        "title": "AI agents hit enterprise",
        "url": "https://example.com/story",
        "source": "hackernews",
        "gate_score": 8,
        "gate_reason": "real deployment lesson",
        "drafts": {"linkedin": "My LinkedIn post.", "twitter": "My tweet."},
    }]
    html = agent.build_email_html(items, gate_log="")
    assert "AI agents hit enterprise" in html
    assert "My LinkedIn post." in html
    assert "My tweet." in html


def test_build_email_html_includes_gate_log():
    items = [{
        "title": "Test story",
        "url": "https://example.com",
        "source": "rss:Test",
        "gate_score": 7,
        "gate_reason": "relevant",
        "drafts": {"linkedin": "li", "twitter": "tw"},
    }]
    html = agent.build_email_html(items, gate_log="✓ [8/10] Test story — relevant")
    assert "✓ [8/10] Test story — relevant" in html


# ── call_openrouter ────────────────────────────────────────────────────────────

def test_call_openrouter_returns_stripped_content():
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "  Model reply  "}}]
    }
    mock_resp.raise_for_status.return_value = None

    with patch("agent.requests.post", return_value=mock_resp):
        result = agent.call_openrouter("some-model", "hello", 100)

    assert result == "Model reply"


def test_call_openrouter_raises_on_http_error():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = Exception("HTTP 429 Too Many Requests")

    with patch("agent.requests.post", return_value=mock_resp):
        with pytest.raises(Exception, match="HTTP 429"):
            agent.call_openrouter("some-model", "hello", 100)
