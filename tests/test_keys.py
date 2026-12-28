import os
import stat

import pytest

from prayer1.errors import PrayerError
from prayer1.keys import (
	fingerprint_hex,
	generate_pq_private_key_file,
	generate_private_key_file,
	load_or_create_pq_private_key,
	load_or_create_private_key,
	load_pq_private_key,
	load_private_key,
	pq_public_key_b64,
	public_key_b64,
)


def test_generate_creates_restrictive_key(tmp_path):
	path = tmp_path / "prayer.key"
	key = generate_private_key_file(path)
	mode = stat.S_IMODE(path.stat().st_mode)
	assert mode == 0o600
	assert path.read_text(encoding="utf-8").startswith("-----BEGIN")
	assert len(public_key_b64(key.public_key())) == 44
	assert len(fingerprint_hex(key.public_key())) == 64


def test_never_overwrite_existing_key(tmp_path):
	path = tmp_path / "prayer.key"
	generate_private_key_file(path)
	original = path.read_bytes()
	with pytest.raises(PrayerError, match="refusing to overwrite"):
		generate_private_key_file(path)
	assert path.read_bytes() == original


def test_load_or_create_reuses_existing(tmp_path):
	path = tmp_path / "prayer.key"
	first, created = load_or_create_private_key(path)
	assert created is True
	second, created_again = load_or_create_private_key(path)
	assert created_again is False
	assert public_key_b64(first.public_key()) == public_key_b64(second.public_key())
	load_private_key(path)


def test_reject_open_permissions(tmp_path):
	path = tmp_path / "prayer.key"
	generate_private_key_file(path)
	os.chmod(path, 0o644)
	with pytest.raises(PrayerError, match="permissions are too open"):
		load_or_create_private_key(path)


def test_generate_mldsa_key_never_overwrites(tmp_path):
	path = tmp_path / "prayer-mldsa.key"
	key = generate_pq_private_key_file(path)
	assert stat.S_IMODE(path.stat().st_mode) == 0o600
	assert len(pq_public_key_b64(key.public_key())) == 1752
	original = path.read_bytes()
	with pytest.raises(PrayerError, match="refusing to overwrite"):
		generate_pq_private_key_file(path)
	assert path.read_bytes() == original
	loaded, created = load_or_create_pq_private_key(path)
	assert created is False
	assert pq_public_key_b64(loaded.public_key()) == pq_public_key_b64(key.public_key())
	load_pq_private_key(path)
