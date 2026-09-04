import pytest
from backend.transcriber import clean_and_normalize_text, clean_and_semantic_group


def test_clean_and_normalize_text():
    raw = "Hello [Music] world, this is thro pick and claude fable with fable 5."
    cleaned = clean_and_normalize_text(raw)
    assert "[Music]" not in cleaned
    assert "Anthropic" in cleaned
    assert "Claude Sonnet" in cleaned
    assert "Sonnet 3.5" in cleaned


def test_semantic_grouping_basic():
    snippets = [
        {"start": 0.0, "duration": 1.5, "text": "Hello everyone."},
        {"start": 1.5, "duration": 2.0, "text": "Welcome to this new video."},
        {"start": 3.5, "duration": 2.5, "text": "Today we will talk about AI."}
    ]
    grouped = clean_and_semantic_group(snippets, max_dur=10.0, min_dur=3.0)
    assert len(grouped) >= 1
    assert grouped[0]["start"] == 0.0
    assert "Hello everyone" in grouped[0]["text"]
    # Check no overlap
    for i in range(len(grouped) - 1):
        assert grouped[i]["end"] <= grouped[i + 1]["start"] + 0.01


def test_empty_snippets():
    assert clean_and_semantic_group([]) == []


def test_semantic_grouping_respects_pauses():
    snippets = [
        {"start": 0.0, "duration": 1.0, "text": "Hello world"},
        {"start": 2.5, "duration": 1.5, "text": "Next sentence after silence"}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2, "Segments across 1.5s gap should NEVER be merged into a single segment!"
    assert grouped[0]["start"] == 0.0
    assert grouped[1]["start"] == 2.5
    # Speech Alignment metrics check
    assert grouped[0]["pause_after"] == 1.5
    assert grouped[0]["max_window"] == 2.5
    assert grouped[1]["pause_after"] == 0.0
    assert grouped[1]["max_window"] == 1.5

