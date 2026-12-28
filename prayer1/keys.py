"""Ed25519 key loading, generation, and fingerprints."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
	Ed25519PrivateKey,
	Ed25519PublicKey,
)

from prayer1.codec import b64decode_exact, b64encode
from prayer1.errors import PrayerError

DEFAULT_KEY_PATH = "prayer.key"
PRIVATE_MODE = 0o600


def public_key_b64(public_key: Ed25519PublicKey) -> str:
	return b64encode(public_key.public_bytes_raw())


def fingerprint_hex(public_key: Ed25519PublicKey | bytes | str) -> str:
	"""SHA-256 fingerprint of the raw 32-byte public key, lowercase hex."""
	if isinstance(public_key, Ed25519PublicKey):
		raw = public_key.public_bytes_raw()
	elif isinstance(public_key, bytes):
		raw = public_key
	else:
		raw = b64decode_exact(public_key, 32, "public key")
	return hashlib.sha256(raw).hexdigest()


def parse_public_key(value: str) -> Ed25519PublicKey:
	raw = b64decode_exact(value.strip(), 32, "public key")
	return Ed25519PublicKey.from_public_bytes(raw)


def parse_fingerprint(value: str) -> str:
	text = value.strip().lower().replace(":", "").replace(" ", "")
	if text.startswith("sha256="):
		text = text[7:]
	if len(text) != 64 or any(c not in "0123456789abcdef" for c in text):
		raise PrayerError("fingerprint must be a SHA-256 hex digest of the raw public key")
	return text


def load_private_key(path: str | Path) -> Ed25519PrivateKey:
	key_path = Path(path)
	try:
		data = key_path.read_bytes()
	except OSError as exc:
		raise PrayerError(f"cannot read private key {key_path}: {exc}") from exc
	try:
		loaded = serialization.load_pem_private_key(data, password=None)
	except (ValueError, TypeError) as exc:
		raise PrayerError(f"private key {key_path} is not a valid unencrypted PEM key") from exc
	if not isinstance(loaded, Ed25519PrivateKey):
		raise PrayerError(f"private key {key_path} is not an Ed25519 key")
	return loaded


def generate_private_key_file(path: str | Path) -> Ed25519PrivateKey:
	"""Create a new key file. Never overwrite an existing path."""
	key_path = Path(path)
	private_key = Ed25519PrivateKey.generate()
	pem = private_key.private_bytes(
		encoding=serialization.Encoding.PEM,
		format=serialization.PrivateFormat.PKCS8,
		encryption_algorithm=serialization.NoEncryption(),
	)
	flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
	try:
		fd = os.open(key_path, flags, PRIVATE_MODE)
	except FileExistsError as exc:
		raise PrayerError(f"refusing to overwrite existing key file {key_path}") from exc
	except OSError as exc:
		raise PrayerError(f"cannot create private key {key_path}: {exc}") from exc
	try:
		with os.fdopen(fd, "wb") as handle:
			handle.write(pem)
			handle.flush()
			os.fsync(handle.fileno())
	except Exception:
		try:
			key_path.unlink()
		except OSError:
			pass
		raise
	os.chmod(key_path, PRIVATE_MODE)
	return private_key


def load_or_create_private_key(path: str | Path) -> tuple[Ed25519PrivateKey, bool]:
	"""Load an existing key, or generate one if the path is missing.

	Returns (key, created). Never overwrites an existing file.
	"""
	key_path = Path(path)
	if key_path.exists():
		if not key_path.is_file():
			raise PrayerError(f"key path exists and is not a file: {key_path}")
		mode = stat.S_IMODE(key_path.stat().st_mode)
		if mode & 0o077:
			raise PrayerError(
				f"private key {key_path} permissions are too open ({oct(mode)}); expected 0600 or stricter"
			)
		return load_private_key(key_path), False
	return generate_private_key_file(key_path), True
