from backend.transcriber import clean_and_normalize_text, clean_and_semantic_group


def test_clean_and_normalize_text():
    raw = "Hello [Music] world, this is thro pick and claude fable with fable 5."
    cleaned = clean_and_normalize_text(raw)
    assert "[Music]" not in cleaned
    assert "Anthropic" in cleaned
    # Haqiqiy model nomlari boşqa nomga almaştirilmasligi kerak
    assert "claude fable with fable 5" in cleaned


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


def test_deduplicate_identical_consecutive_snippets():
    snippets = [
        {"start": 0.0, "duration": 0.5, "text": "Behind me are 100 cops."},
        {"start": 0.0, "duration": 0.5, "text": "Behind me are 100 cops."},
        {"start": 0.5, "duration": 1.5, "text": "Behind me are 100 cops."},
        {"start": 2.0, "duration": 2.0, "text": "And if they catch us, they win."}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2
    assert grouped[0]["text"] == "Behind me are 100 cops."
    assert grouped[1]["text"] == "And if they catch us, they win."


def test_deduplicate_rolling_window_captions():
    snippets = [
        {"start": 10.0, "duration": 1.5, "text": "Drive Jimmy! Drive!"},
        {"start": 10.5, "duration": 2.0, "text": "Drive! Get out of here!"},
        {"start": 12.5, "duration": 2.0, "text": "Get out of here! Dude they are right on us!"}
    ]
    grouped = clean_and_semantic_group(snippets)
    # Shouldn't repeat "Drive!" or "Get out of here!"
    full_text = " ".join([g["text"] for g in grouped])
    assert full_text.count("Get out of here") == 1


def test_deduplicate_internal_stutters():
    raw = "Start the timer! Start the timer! Start the timer! Drive Jimmy!"
    cleaned = clean_and_normalize_text(raw)
    assert cleaned == "Start the timer! Drive Jimmy!"


def test_tail_to_head_overlap_trimming():
    snippets = [
        {"start": 0.0, "duration": 2.0, "text": "This is the final step."},
        {"start": 2.1, "duration": 2.5, "text": "Step which we must take together now."}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2
    assert grouped[0]["text"] == "This is the final step."
    assert grouped[1]["text"].startswith("which we must take")
    assert not grouped[1]["text"].lower().startswith("step")


def test_podcast_speaker_turn_with_chevrons():
    snippets = [
        {"start": 10.0, "duration": 2.2, "text": "What do you think about AI?"},
        {"start": 12.3, "duration": 2.5, "text": ">> I think it will change everything."}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2, "Speaker turn with >> must create a separate segment!"
    assert grouped[0]["start"] == 10.0
    assert grouped[0]["text"] == "What do you think about AI?"
    assert grouped[1]["start"] == 12.3
    # Chevrons must be cleanly stripped from final spoken text
    assert grouped[1]["text"] == "I think it will change everything."


def test_podcast_speaker_turn_with_dialogue_dashes():
    snippets = [
        {"start": 5.0, "duration": 1.8, "text": "- Did you see the results?"},
        {"start": 6.9, "duration": 2.2, "text": "- Yes they look amazing."}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2, "Dialogue dash must create separate segments for each speaker!"
    assert grouped[0]["text"] == "Did you see the results?"
    assert grouped[1]["text"] == "Yes they look amazing."


def test_podcast_conversational_turn_on_question_mark():
    snippets = [
        {"start": 0.0, "duration": 2.0, "text": "Can you explain that in detail?"},
        {"start": 2.2, "duration": 2.5, "text": "Sure let me break it down."}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2, "Question followed by short pause in conversation must split!"
    assert grouped[0]["text"] == "Can you explain that in detail?"
    assert grouped[1]["text"] == "Sure let me break it down."


def test_multi_speaker_within_single_snippet():
    snippets = [
        {"start": 10.0, "duration": 4.0, "text": "Are you ready? >> Yes I am."}
    ]
    grouped = clean_and_semantic_group(snippets)
    assert len(grouped) == 2, "Multi-speaker single line must be split into two separate timed segments!"
    assert grouped[0]["text"] == "Are you ready?"
    assert grouped[1]["text"] == "Yes I am."
    assert grouped[0]["start"] < grouped[1]["start"]




