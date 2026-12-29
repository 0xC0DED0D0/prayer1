from prayer1.affix import (
	DEFAULT_PREFIX,
	DEFAULT_SUFFIX,
	apply_suffix,
	ends_with_suffix,
	strip_suffix,
	text_starts_with_prefix,
)


def test_default_affixes():
	assert DEFAULT_PREFIX == "+JMJ+"
	assert DEFAULT_SUFFIX == "Amen."


def test_amen_suffix_is_detected_without_duplication():
	assert ends_with_suffix("Kyrie, eleison. Amen.", "Amen.")
	assert ends_with_suffix("Kyrie, eleison. Amen", "Amen.")
	assert ends_with_suffix("Kyrie, eleison. amen.", "Amen.")
	assert ends_with_suffix("AMEN", "Amen.")
	text, added, present = apply_suffix("Kyrie, eleison. Amen.", "Amen.")
	assert text == "Kyrie, eleison. Amen."
	assert added is False
	assert present is True
	text, added, present = apply_suffix("Kyrie, eleison.", "Amen.")
	assert text == "Kyrie, eleison. Amen."
	assert added is True
	assert present is False


def test_strip_amen_suffix():
	assert strip_suffix("Kyrie, eleison. Amen.", "Amen.") == "Kyrie, eleison."
	assert strip_suffix("Kyrie, eleison. Amen", "Amen.") == "Kyrie, eleison."


def test_prefix_already_present():
	assert text_starts_with_prefix("+JMJ+ Kyrie, eleison.", "+JMJ+")
	assert not text_starts_with_prefix("Kyrie, eleison.", "+JMJ+")
