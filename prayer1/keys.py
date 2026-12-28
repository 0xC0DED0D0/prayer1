"""Ed25519 and ML-DSA-44 key loading, generation, and fingerprints."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
	Ed25519PrivateKey,
	Ed25519PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.mldsa import (
	MLDSA44PrivateKey,
	MLDSA44PublicKey,
)

from prayer1.codec import MLDSA44_PUBLIC_LEN, b64decode_exact, b64encode
from prayer1.errors import PrayerError

DEFAULT_KEY_PATH = "prayer.key"
DEFAULT_PQ_KEY_PATH = "prayer-mldsa.key"
PRIVATE_MODE = 0o600
_MLDSA_READY = False


def require_mldsa() -> None:
	global _MLDSA_READY
	if _MLDSA_READY:
		return
	try:
		MLDSA44PrivateKey.generate()
	except UnsupportedAlgorithm as exc:
		raise PrayerError(
			"ML-DSA-44 is not available. Install cryptography>=48 with a wheel or OpenSSL 3.5+ backend."
		) from exc
	_MLDSA_READY = True


def public_key_b64(public_key: Ed25519PublicKey) -> str:
	return b64encode(public_key.public_bytes_raw())


def pq_public_key_b64(public_key: MLDSA44PublicKey) -> str:
	return b64encode(public_key.public_bytes_raw())


def fingerprint_hex(public_key: Ed25519PublicKey | bytes | str) -> str:
	"""SHA-256 fingerprint of the raw 32-byte Ed25519 public key, lowercase hex."""
	if isinstance(public_key, Ed25519PublicKey):
		raw = public_key.public_bytes_raw()
	elif isinstance(public_key, bytes):
		raw = public_key
	else:
		raw = b64decode_exact(public_key, 32, "public key")
	return hashlib.sha256(raw).hexdigest()


def pq_fingerprint_hex(public_key: MLDSA44PublicKey | bytes | str) -> str:
	"""SHA-256 fingerprint of the raw 1312-byte ML-DSA-44 public key."""
	if isinstance(public_key, MLDSA44PublicKey):
		raw = public_key.public_bytes_raw()
	elif isinstance(public_key, bytes):
		raw = public_key
	else:
		raw = b64decode_exact(public_key, MLDSA44_PUBLIC_LEN, "ML-DSA public key")
	return hashlib.sha256(raw).hexdigest()


def hybrid_fingerprint_hex(
	ed_key: Ed25519PublicKey | bytes | str,
	pq_key: MLDSA44PublicKey | bytes | str,
) -> str:
	"""SHA-256 of the concatenated raw Ed25519 and ML-DSA-44 public keys."""
	if isinstance(ed_key, Ed25519PublicKey):
		ed_raw = ed_key.public_bytes_raw()
	elif isinstance(ed_key, bytes):
		ed_raw = ed_key
	else:
		ed_raw = b64decode_exact(ed_key, 32, "public key")
	if isinstance(pq_key, MLDSA44PublicKey):
		pq_raw = pq_key.public_bytes_raw()
	elif isinstance(pq_key, bytes):
		pq_raw = pq_key
	else:
		pq_raw = b64decode_exact(pq_key, MLDSA44_PUBLIC_LEN, "ML-DSA public key")
	return hashlib.sha256(ed_raw + pq_raw).hexdigest()


def parse_public_key(value: str) -> Ed25519PublicKey:
	raw = b64decode_exact(value.strip(), 32, "public key")
	return Ed25519PublicKey.from_public_bytes(raw)


def parse_pq_public_key(value: str) -> MLDSA44PublicKey:
	require_mldsa()
	raw = b64decode_exact(value.strip(), MLDSA44_PUBLIC_LEN, "ML-DSA public key")
	return MLDSA44PublicKey.from_public_bytes(raw)


def parse_fingerprint(value: str) -> str:
	text = value.strip().lower().replace(":", "").replace(" ", "")
	if text.startswith("sha256="):
		text = text[7:]
	if len(text) != 64 or any(c not in "0123456789abcdef" for c in text):
		raise PrayerError("fingerprint must be a SHA-256 hex digest of the raw public key")
	return text


def _read_pem(path: Path) -> bytes:
	try:
		return path.read_bytes()
	except OSError as exc:
		raise PrayerError(f"cannot read private key {path}: {exc}") from exc


def load_private_key(path: str | Path) -> Ed25519PrivateKey:
	key_path = Path(path)
	data = _read_pem(key_path)
	try:
		loaded = serialization.load_pem_private_key(data, password=None)
	except (ValueError, TypeError) as exc:
		raise PrayerError(f"private key {key_path} is not a valid unencrypted PEM key") from exc
	if not isinstance(loaded, Ed25519PrivateKey):
		raise PrayerError(f"private key {key_path} is not an Ed25519 key")
	return loaded


def load_pq_private_key(path: str | Path) -> MLDSA44PrivateKey:
	require_mldsa()
	key_path = Path(path)
	data = _read_pem(key_path)
	try:
		loaded = serialization.load_pem_private_key(data, password=None)
	except (ValueError, TypeError) as exc:
		raise PrayerError(f"private key {key_path} is not a valid unencrypted PEM key") from exc
	if not isinstance(loaded, MLDSA44PrivateKey):
		raise PrayerError(f"private key {key_path} is not an ML-DSA-44 key")
	return loaded


def _write_new_key(path: Path, pem: bytes) -> None:
	flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
	try:
		fd = os.open(path, flags, PRIVATE_MODE)
	except FileExistsError as exc:
		raise PrayerError(f"refusing to overwrite existing key file {path}") from exc
	except OSError as exc:
		raise PrayerError(f"cannot create private key {path}: {exc}") from exc
	try:
		with os.fdopen(fd, "wb") as handle:
			handle.write(pem)
			handle.flush()
			os.fsync(handle.fileno())
	except Exception:
		try:
			path.unlink()
		except OSError:
			pass
		raise
	os.chmod(path, PRIVATE_MODE)


def generate_private_key_file(path: str | Path) -> Ed25519PrivateKey:
	"""Create a new Ed25519 key file. Never overwrite an existing path."""
	key_path = Path(path)
	private_key = Ed25519PrivateKey.generate()
	pem = private_key.private_bytes(
		encoding=serialization.Encoding.PEM,
		format=serialization.PrivateFormat.PKCS8,
		encryption_algorithm=serialization.NoEncryption(),
	)
	_write_new_key(key_path, pem)
	return private_key


def generate_pq_private_key_file(path: str | Path) -> MLDSA44PrivateKey:
	"""Create a new ML-DSA-44 key file. Never overwrite an existing path."""
	require_mldsa()
	key_path = Path(path)
	private_key = MLDSA44PrivateKey.generate()
	pem = private_key.private_bytes(
		encoding=serialization.Encoding.PEM,
		format=serialization.PrivateFormat.PKCS8,
		encryption_algorithm=serialization.NoEncryption(),
	)
	_write_new_key(key_path, pem)
	return private_key


def _check_existing_key_path(key_path: Path) -> None:
	if not key_path.is_file():
		raise PrayerError(f"key path exists and is not a file: {key_path}")
	mode = stat.S_IMODE(key_path.stat().st_mode)
	if mode & 0o077:
		raise PrayerError(
			f"private key {key_path} permissions are too open ({oct(mode)}); expected 0600 or stricter"
		)


def load_or_create_private_key(path: str | Path) -> tuple[Ed25519PrivateKey, bool]:
	"""Load an existing Ed25519 key, or generate one if the path is missing."""
	key_path = Path(path)
	if key_path.exists():
		_check_existing_key_path(key_path)
		return load_private_key(key_path), False
	return generate_private_key_file(key_path), True


def load_or_create_pq_private_key(path: str | Path) -> tuple[MLDSA44PrivateKey, bool]:
	"""Load an existing ML-DSA-44 key, or generate one if the path is missing."""
	key_path = Path(path)
	if key_path.exists():
		_check_existing_key_path(key_path)
		return load_pq_private_key(key_path), False
	return generate_pq_private_key_file(key_path), True
