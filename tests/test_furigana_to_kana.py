from api.card_service import furigana_to_kana


def test_kana_before_furigana_kanji_survives():
    # Regression: greedy base capture used to eat the particle に in に住[す].
    assert furigana_to_kana("四年間[よねんかん]日本[にほん]に住[す]んでいました。") == "よねんかんにほんにすんでいました。"


def test_okurigana_and_particles():
    assert furigana_to_kana("私[わたし]は本[ほん]を読[よ]む") == "わたしはほんをよむ"


def test_delimiter_space_dropped():
    assert furigana_to_kana("お 茶[ちゃ]を 飲[の]む") == "おちゃをのむ"


def test_plain_kana_untouched():
    assert furigana_to_kana("ただのかな。") == "ただのかな。"
