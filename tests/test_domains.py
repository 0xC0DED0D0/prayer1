import pytest

from prayer1.domains import normalize_domain, record_name
from prayer1.errors import PrayerError


def test_normalize_lowercases_and_strips_trailing_dot():
	assert normalize_domain("Example.COM.") == "example.com"


def test_normalize_idna():
	assert normalize_domain("Bücher.Example") == "xn--bcher-kva.example"


def test_record_name_uses_prayer_prefix_by_default():
	assert record_name("Example.COM.") == "_prayer.example.com"


def test_record_name_apex():
	assert record_name("Example.COM.", apex=True) == "example.com"


def test_reject_empty_and_root():
	with pytest.raises(PrayerError):
		normalize_domain(" ")
	with pytest.raises(PrayerError):
		normalize_domain(".")


@pytest.mark.parametrize(
	"value",
	[
		"example.com/evil",
		"http://example.com",
		"example.com:53",
		"example.com@x",
		"-bad.example.com",
		"bad-.example.com",
		"example..com",
		"*.example.com",
		"example.com evil",
	],
)
def test_reject_invalid_hostnames(value):
	with pytest.raises(PrayerError):
		normalize_domain(value)
