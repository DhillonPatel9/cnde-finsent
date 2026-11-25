import math

from transform.rules import normalize_headline


def test_lowercase_punctuation_whitespace():
    assert normalize_headline("  NVIDIA's   Q3: Beats!  ") == "nvidias q3 beats"


def test_syndicated_variants_match():
    a = normalize_headline("Boeing Shares Fall -- Report")
    b = normalize_headline("boeing shares fall: report")
    assert a == b


def test_missing_values_are_empty():
    assert normalize_headline(None) == ""
    assert normalize_headline(math.nan) == ""
    assert normalize_headline("   ") == ""


def test_unicode_normalized():
    assert normalize_headline("Ｘｏｍ ＥＡＲＮＩＮＧＳ") == "xom earnings"
