from unittest.mock import patch, MagicMock
import quality_gate


# ── filter_by_score ────────────────────────────────────────────────────────────

def test_filter_by_score_drops_items_below_threshold():
    items = [
        {"title": "A", "gate_score": 8},
        {"title": "B", "gate_score": 5},  # below threshold of 6
        {"title": "C", "gate_score": 6},
    ]
    result = quality_gate.filter_by_score(items, threshold=6)
    titles = [i["title"] for i in result]
    assert "B" not in titles
    assert "A" in titles
    assert "C" in titles


def test_filter_by_score_limits_to_max_results_and_sorts_by_score():
    items = [{"title": str(i), "gate_score": i} for i in range(1, 10)]  # 1..9
    result = quality_gate.filter_by_score(items, threshold=1, max_results=3)
    assert len(result) == 3
    assert result[0]["gate_score"] == 9  # highest first


# ── explain_gate_decisions ─────────────────────────────────────────────────────

def test_explain_gate_decisions_marks_passed_and_failed():
    items = [
        {"title": "Good story", "gate_score": 7, "gate_reason": "relevant"},
        {"title": "Bad story",  "gate_score": 3, "gate_reason": "hype"},
    ]
    log = quality_gate.explain_gate_decisions(items)
    assert "✓" in log
    assert "✗" in log
    assert "Good story" in log
    assert "Bad story" in log


# ── score_item ─────────────────────────────────────────────────────────────────

def test_score_item_parses_valid_response():
    item = {"title": "LLM pricing drops again", "source": "hackernews", "snippet": "details"}
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": '{"score": 8, "reason": "pricing shift matters"}'}}]
    }
    mock_resp.raise_for_status.return_value = None

    with patch("quality_gate.requests.post", return_value=mock_resp):
        result = quality_gate.score_item(item, openrouter_api_key="test-key")

    assert result["gate_score"] == 8
    assert result["gate_reason"] == "pricing shift matters"


def test_score_item_parses_markdown_fenced_json():
    item = {"title": "Some story", "source": "rss", "snippet": ""}
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": '```json\n{"score": 6, "reason": "ok signal"}\n```'}}]
    }
    mock_resp.raise_for_status.return_value = None

    with patch("quality_gate.requests.post", return_value=mock_resp):
        result = quality_gate.score_item(item, openrouter_api_key="test-key")

    assert result["gate_score"] == 6


def test_score_item_returns_zero_on_network_error():
    item = {"title": "Some story", "source": "rss", "snippet": ""}
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = Exception("network error")

    with patch("quality_gate.requests.post", return_value=mock_resp):
        result = quality_gate.score_item(item, openrouter_api_key="test-key")

    assert result["gate_score"] == 0
