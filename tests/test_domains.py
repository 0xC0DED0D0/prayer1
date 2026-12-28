import pytest

from prayer1.domains import normalize_domain, record_name
from prayer1.errors import PrayerError


def test_normalize_lowercases_and_strips_trailing_dot():
	assert normalize_domain("Example.COM.") == "example.com"


def test_normalize_idna():
	assert normalize_domain("Bücher.Example") == "xn--bcher-kva.example"


def test_record_name_uses_prayer_prefix():
	assert record_name("Example.COM.") == "_prayer.example.com"


def test_reject_empty_and_root():
	with pytest.raises(PrayerError):
		normalize_domain(" ")
	with pytest.raises(PrayerError):
		normalize_domain(".")
