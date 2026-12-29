import pytest

from prayer1.codec import MAX_TXT_STRING
from prayer1.errors import PrayerError
from prayer1.shorten import (
	fits_single_txt_string,
	overflow_warning,
	prayer_text_budget,
	record_byte_length,
	shorten_prayer_text,
	suggested_excerpt,
)


def test_budget_accounts_for_tag_and_prefix():
	assert prayer_text_budget() == 255 - len("v=prayer1 ")
	assert prayer_text_budget("+JMJ+") == 255 - len("v=prayer1 ") - len("+JMJ+") - 1


def test_short_text_is_returned_collapsed_and_unchanged_in_content():
	text = "Kyrie, eleison."
	assert shorten_prayer_text(text) == text
	assert shorten_prayer_text("Kyrie,\n eleison.") == "Kyrie, eleison."
	assert fits_single_txt_string(text)


def test_first_stanza_is_preferred_when_it_fits():
	text = "Adoro te devote, latens Deitas, Quae sub his figuris vere latitas.\n\n" + (
		"Visus, tactus, gustus in te fallitur. " * 12
	)
	assert not fits_single_txt_string(text)
	short = shorten_prayer_text(text)
	assert short == "Adoro te devote, latens Deitas, Quae sub his figuris vere latitas."
	assert fits_single_txt_string(short)


def test_sentence_boundary_is_preferred_over_later_text():
	first = "Domine Deus, firma fide credo. "
	rest = "In hac fide vivere et mori statuo. " + ("Amen " * 40)
	text = first + rest
	assert not fits_single_txt_string(text)
	short = shorten_prayer_text(text)
	assert short.endswith(".")
	assert short.startswith("Domine Deus, firma fide credo.")
	assert fits_single_txt_string(short)
	assert len(short) < len(text)


def test_clause_boundary_when_no_sentence_fits():
	text = "Sancte Michael Archangele, defende nos in praelio; " + ("contra diabolum " * 20)
	short = shorten_prayer_text(text)
	assert short.endswith(";")
	assert fits_single_txt_string(short)


def test_word_boundary_ellipsis_fallback():
	text = " ".join(["verbum"] * 80)
	short = shorten_prayer_text(text)
	assert short.endswith("...")
	assert "  " not in short
	assert fits_single_txt_string(short)
	assert not short[:-3].endswith(" ")


def test_prefix_reduces_available_budget():
	text = "Ave Maria, gratia plena. " * 8
	plain = shorten_prayer_text(text)
	prefixed = shorten_prayer_text(text, prefix="+JMJ+")
	assert record_byte_length(plain) <= MAX_TXT_STRING
	assert record_byte_length(prefixed, "+JMJ+") <= MAX_TXT_STRING
	assert len(prefixed) <= len(plain)


def test_overflow_warning_includes_counts_and_fit_hint():
	text = "Long prayer text. " * 30
	warning = overflow_warning(text)
	actual = record_byte_length(text)
	_short, value, fitted = suggested_excerpt(text)
	assert f"{actual} / 255 bytes" in warning
	assert (
		"Don't overdo it: keep it to one TXT record (<= 255 bytes) rather than bloating DNS" in warning
	)
	assert f"{fitted} / 255 bytes" in warning
	assert value in warning
	assert "--fit" in warning
	assert fitted <= 255


def test_prefix_too_long_is_rejected():
	with pytest.raises(PrayerError, match="prefix leaves no room"):
		prayer_text_budget("x" * 250)


def test_budget_accounts_for_suffix():
	assert prayer_text_budget(suffix="Amen.") == 255 - len("v=prayer1 ") - len("Amen.") - 1
	assert prayer_text_budget("+JMJ+", "Amen.") == (
		255 - len("v=prayer1 ") - len("+JMJ+") - 1 - len("Amen.") - 1
	)


def test_fit_preserves_suffix_amen():
	text = ("Long prayer text. " * 30) + "Amen."
	short = shorten_prayer_text(text, prefix="+JMJ+", suffix="Amen.")
	assert short.endswith("Amen.")
	assert short.count("Amen.") == 1
	assert fits_single_txt_string(short, "+JMJ+")


def test_custom_max_txt_bytes_shortens_below_255():
	text = "Long prayer text. " * 30
	short = shorten_prayer_text(text, prefix="+JMJ+", suffix="Amen.", max_txt_bytes=120)
	assert short.endswith("Amen.")
	assert record_byte_length(short, "+JMJ+") <= 120
	assert not fits_single_txt_string(text, "+JMJ+", 120)
