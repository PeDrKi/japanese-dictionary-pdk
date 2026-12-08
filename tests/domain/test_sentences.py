from domain.notes import split_sentences, pair_info, SENT_TODO


def test_split_sentences():
    assert split_sentences("今日は雨です。でも行きます！「本当？」はい。") == ["今日は雨です。", "でも行きます！", "「本当？」", "はい。"]
    assert split_sentences("ありがとう") == ["ありがとう"]
    assert split_sentences("") == []


def test_pair_info_levels():
    jp = "今日は雨です。でも行きます！\n明日は晴れです。"
    assert pair_info(jp, "a\nb")["level"] == "para"
    assert pair_info(jp, "a\nb\nc")["level"] == "sent"
    assert pair_info(jp, "a\nb\nc\nd")["level"] == "none"
    assert pair_info(jp, "")["level"] == "none"
    assert SENT_TODO == "…"
