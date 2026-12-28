import pytest

from prayer1.codec import (
	ascii_fold,
	build_record_value,
	collapse_whitespace,
	is_prayer_record,
	join_txt_strings,
	prepare_text,
	split_txt_strings,
	try_join_txt_strings,
)
from prayer1.errors import PrayerError
from prayer1.records import build_prayer_record


def test_collapse_whitespace_and_newlines():
	assert collapse_whitespace("Ave\nMaria,  gratia\tplena.") == "Ave Maria, gratia plena."


def test_ascii_fold_transliterates_latin_accents():
	assert ascii_fold("Kyrie eléison") == "Kyrie eleison"
	assert ascii_fold("Æterna") == "AEterna"
	assert ascii_fold("pǽnitet") == "paenitet"
	assert ascii_fold("sǽcula") == "saecula"


def test_prepare_text_rejects_non_ascii_without_fold():
	with pytest.raises(PrayerError, match="printable ASCII"):
		prepare_text("Kyrie eléison", ascii_fold_enabled=False, what="prayer text")


def test_prepare_text_ascii_fold():
	assert (
		prepare_text("Kyrie eléison", ascii_fold_enabled=True, what="prayer text") == "Kyrie eleison"
	)


def test_reject_quotes_backslashes_and_controls():
	with pytest.raises(PrayerError, match="quotes or backslashes"):
		prepare_text('say "hello"', ascii_fold_enabled=False, what="prayer text")
	with pytest.raises(PrayerError, match="quotes or backslashes"):
		prepare_text("path\\name", ascii_fold_enabled=False, what="prayer text")
	with pytest.raises(PrayerError, match="control"):
		prepare_text("hello\x00world", ascii_fold_enabled=False, what="prayer text")


def test_record_value_prefix_and_spf_distinction():
	plain = build_record_value("Kyrie, eleison.")
	assert plain == "v=prayer1 Kyrie, eleison."
	prefixed = build_prayer_record("Kyrie, eleison.", prefix="+JMJ+")
	assert prefixed == "v=prayer1 +JMJ+ Kyrie, eleison."
	assert not plain.startswith("v=spf1")
	assert is_prayer_record(plain)
	assert not is_prayer_record("v=prayer10 Kyrie, eleison.")
	assert not is_prayer_record("v=prayer1")
	assert not is_prayer_record("v=prayer1 ")
	assert not is_prayer_record("v=prayer1    ")
	assert not is_prayer_record("v=spf1 include:example.net ~all")


def test_split_and_join_long_value_without_added_spaces():
	value = "v=prayer1 " + ("a" * 400)
	chunks = split_txt_strings(value)
	assert all(len(chunk.encode("ascii")) <= 255 for chunk in chunks)
	assert len(chunks) >= 2
	assert join_txt_strings(chunks) == value
	assert "".join(chunks) == value


def test_try_join_reads_ascii_txt():
	assert try_join_txt_strings([b"v=prayer1 ", b"Kyrie, eleison."]) == "v=prayer1 Kyrie, eleison."
