"""Command-line interface for prayer1."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from prayer1 import __version__
from prayer1.codec import ALG_ED25519, ALG_HYBRID
from prayer1.comments import comment_for
from prayer1.domains import normalize_domain
from prayer1.errors import PrayerError
from prayer1.keys import (
	DEFAULT_KEY_PATH,
	DEFAULT_PQ_KEY_PATH,
	fingerprint_hex,
	hybrid_fingerprint_hex,
	load_or_create_pq_private_key,
	load_or_create_private_key,
	load_pq_private_key,
	load_private_key,
	pq_fingerprint_hex,
	pq_public_key_b64,
	public_key_b64,
)
from prayer1.output import (
	CLOUDFLARE_TTL,
	DEFAULT_TTL,
	FORMATS,
	assert_safe_output_path,
	make_records,
	render,
	write_output_file,
	write_per_domain,
)
from prayer1.records import build_parked_record, sign_head_record, sign_hybrid_records
from prayer1.verify import verify_head


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="prayer1",
		description=(
			"Proof-of-concept tool that generates signed DNS TXT ownership records "
			"and verifies them by reading DNS. It never changes DNS."
		),
	)
	parser.add_argument("--version", action="version", version=f"prayer1 {__version__}")
	sub = parser.add_subparsers(dest="command", required=True)

	generate = sub.add_parser("generate", help="sign records and write zone output")
	generate.add_argument("--head", required=True, help="head domain, for example example.com")
	generate.add_argument(
		"--own",
		action="append",
		required=True,
		dest="own",
		help="parked domain claimed by the head; repeat for each domain",
	)
	generate.add_argument("--text", required=True, help="free text stored in the head record")
	generate.add_argument(
		"--parked-text",
		help="optional free text stored on each parked record (unsigned)",
	)
	generate.add_argument("--set", dest="set_name", default="guardian", help="set= label")
	generate.add_argument(
		"--alg",
		choices=(ALG_HYBRID, ALG_ED25519),
		default=ALG_HYBRID,
		help="signature scheme (default: hybrid Ed25519 + ML-DSA-44)",
	)
	generate.add_argument("--key", default=DEFAULT_KEY_PATH, help="Ed25519 PKCS8 PEM private key")
	generate.add_argument(
		"--pq-key",
		default=DEFAULT_PQ_KEY_PATH,
		help="ML-DSA-44 PKCS8 PEM private key",
	)
	generate.add_argument(
		"--format",
		choices=FORMATS,
		default="bind",
		help="output format (default: bind)",
	)
	generate.add_argument(
		"--cf-comments",
		action="store_true",
		help="add Cloudflare comments, tags trailer, and TTL 1",
	)
	generate.add_argument(
		"--comment-lang",
		choices=("en", "sv"),
		default="en",
		help="language for Cloudflare comments (default: en)",
	)
	generate.add_argument(
		"--ttl",
		type=int,
		help="TTL override; default 3600, or 1 with --cf-comments",
	)
	generate.add_argument(
		"--outdir",
		help="write one file per domain, because Cloudflare imports one zone at a time",
	)
	generate.add_argument(
		"--output",
		help="write combined output to this file instead of stdout",
	)

	verify = sub.add_parser(
		"verify",
		help=(
			"read DNS and report what was verified; pinned keys authenticate "
			"the head claim, and parked back-pointers are then checked with DNSSEC"
		),
	)
	verify.add_argument("--head", required=True, help="head domain to verify")
	verify.add_argument(
		"--alg",
		choices=(ALG_HYBRID, ALG_ED25519),
		default=ALG_HYBRID,
		help="expected signature scheme (default: hybrid)",
	)
	verify.add_argument("--pubkey", help="pinned base64 Ed25519 public key")
	verify.add_argument("--fingerprint", help="pinned SHA-256 fingerprint of the raw Ed25519 key")
	verify.add_argument("--pq-pubkey", help="pinned base64 ML-DSA-44 public key")
	verify.add_argument(
		"--pq-fingerprint",
		help="pinned SHA-256 fingerprint of the raw ML-DSA-44 public key",
	)
	verify.add_argument(
		"--hybrid-fingerprint",
		help="pinned SHA-256 fingerprint of both raw public keys concatenated",
	)
	verify.add_argument(
		"--dnssec",
		action="store_true",
		help=(
			"require a secure DNSSEC result for every involved record, "
			"using a validating resolver over DoH or DoT"
		),
	)
	verify.add_argument(
		"--doh",
		help="DNS-over-HTTPS URL (default with --dnssec: https://cloudflare-dns.com/dns-query)",
	)
	verify.add_argument("--dot", help="DNS-over-TLS resolver address, for example 1.1.1.1")
	verify.add_argument(
		"--tls-name",
		help="certificate name for DNS-over-TLS (default: cloudflare-dns.com)",
	)

	pubkey = sub.add_parser(
		"pubkey",
		help="print the public keys and fingerprints; never the private keys",
	)
	pubkey.add_argument(
		"--key",
		default=DEFAULT_KEY_PATH,
		help="Ed25519 PKCS8 PEM private key",
	)
	pubkey.add_argument(
		"--pq-key",
		default=DEFAULT_PQ_KEY_PATH,
		help="ML-DSA-44 PKCS8 PEM private key",
	)

	return parser


def cmd_generate(args: argparse.Namespace) -> int:
	if args.output and args.outdir:
		raise PrayerError("choose either --output or --outdir, not both")
	head = normalize_domain(args.head)
	own = [normalize_domain(item) for item in args.own]
	if len(set(own)) != len(own):
		raise PrayerError("duplicate --own domain")
	if head in own:
		raise PrayerError("head domain must not be listed in --own")
	protected = [args.key]
	if args.alg == ALG_HYBRID:
		protected.append(args.pq_key)
	if args.output:
		assert_safe_output_path(args.output, protected)
	private_key, created = load_or_create_private_key(args.key)
	if created:
		print(f"generated private key at {args.key} (mode 0600); keep it offline", file=sys.stderr)
	print(f"public key: {public_key_b64(private_key.public_key())}", file=sys.stderr)
	print(f"fingerprint: {fingerprint_hex(private_key.public_key())}", file=sys.stderr)

	pq_sig_value = None
	if args.alg == ALG_HYBRID:
		pq_key, pq_created = load_or_create_pq_private_key(args.pq_key)
		if pq_created:
			print(
				f"generated ML-DSA private key at {args.pq_key} (mode 0600); keep it offline",
				file=sys.stderr,
			)
		print(f"ml-dsa public key: {pq_public_key_b64(pq_key.public_key())}", file=sys.stderr)
		print(f"ml-dsa fingerprint: {pq_fingerprint_hex(pq_key.public_key())}", file=sys.stderr)
		print(
			"hybrid fingerprint: " + hybrid_fingerprint_hex(private_key.public_key(), pq_key.public_key()),
			file=sys.stderr,
		)
		head_value, pq_sig_value = sign_hybrid_records(
			head, own, args.text, private_key, pq_key, args.set_name
		)
	else:
		head_value = sign_head_record(head, own, args.text, private_key, args.set_name)

	parked = [(domain, build_parked_record(head, args.parked_text)) for domain in own]
	if args.ttl is not None:
		ttl = args.ttl
	elif args.cf_comments:
		ttl = CLOUDFLARE_TTL
	else:
		ttl = DEFAULT_TTL
	if ttl < 0:
		raise PrayerError("TTL must be zero or positive")
	if args.cf_comments:
		comment_for("head-hybrid" if args.alg == ALG_HYBRID else "head", args.comment_lang)
		comment_for("parked", args.comment_lang)
		if args.alg == ALG_HYBRID:
			comment_for("pq-sig", args.comment_lang)
	records = make_records(
		head,
		head_value,
		parked,
		ttl,
		args.cf_comments,
		args.comment_lang,
		pq_sig_value=pq_sig_value,
	)
	if args.outdir:
		written = write_per_domain(
			records,
			args.format,
			args.cf_comments,
			args.outdir,
			protected=protected,
		)
		for path in written:
			print(path)
		return 0
	text = render(records, args.format, args.cf_comments)
	if args.output:
		write_output_file(args.output, text, protected)
	else:
		sys.stdout.write(text)
	return 0


def cmd_verify(args: argparse.Namespace) -> int:
	if args.dnssec and args.doh and args.dot:
		raise PrayerError("choose either --doh or --dot")
	report = verify_head(
		args.head,
		pubkey=args.pubkey,
		fingerprint=args.fingerprint,
		pq_pubkey=args.pq_pubkey,
		pq_fingerprint=args.pq_fingerprint,
		hybrid_fingerprint=args.hybrid_fingerprint,
		alg=args.alg,
		dnssec=args.dnssec,
		doh=args.doh,
		dot=args.dot,
		tls_name=args.tls_name,
	)
	sys.stdout.write(report.render())
	return 0 if report.success else 1


def cmd_pubkey(args: argparse.Namespace) -> int:
	path = Path(args.key)
	if not path.exists():
		raise PrayerError(f"private key not found: {path}")
	private_key = load_private_key(path)
	print(f"public key: {public_key_b64(private_key.public_key())}")
	print(f"fingerprint: {fingerprint_hex(private_key.public_key())}")
	pq_path = Path(args.pq_key)
	if pq_path.exists():
		pq_key = load_pq_private_key(pq_path)
		print(f"ml-dsa public key: {pq_public_key_b64(pq_key.public_key())}")
		print(f"ml-dsa fingerprint: {pq_fingerprint_hex(pq_key.public_key())}")
		print(
			"hybrid fingerprint: " + hybrid_fingerprint_hex(private_key.public_key(), pq_key.public_key())
		)
	return 0


def main(argv: list[str] | None = None) -> int:
	parser = build_parser()
	args = parser.parse_args(argv)
	try:
		if args.command == "generate":
			return cmd_generate(args)
		if args.command == "verify":
			return cmd_verify(args)
		if args.command == "pubkey":
			return cmd_pubkey(args)
		parser.error("unknown command")
		return 2
	except PrayerError as exc:
		print(f"error: {exc}", file=sys.stderr)
		return 2


if __name__ == "__main__":
	raise SystemExit(main())
