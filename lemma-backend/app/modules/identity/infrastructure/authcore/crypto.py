"""Key material and token primitives for the embedded auth core.

Everything secret is derived from one installation secret (``AUTH_CORE_SECRET``),
with HKDF and a distinct label per use. Every backend process of an
installation -- the API and its workers -- derives the same keys from the same
secret, so there is no key table to create, race over or distribute: a token one
process signs, another verifies.

* **Access tokens** are ES256 JWTs. The signing key is a P-256 scalar derived
  from the secret; its ``kid`` starts with ``d-`` because SuperTokens' SDK
  refuses a token whose key kind does not match ``use_dynamic_access_token_signing_key``
  (true, its default, which this backend keeps).
* **Refresh tokens** are opaque to the client: a session handle, the hash of the
  parent token they were minted from, and a nonce, MAC'd. The MAC is what stops
  a client claiming a parent: ``parentRefreshTokenHash2`` is computable by anyone
  holding an access token (it is ``sha256(refreshTokenHash1)``), so an unsigned
  claim would let them mint a child of the live token.
* **Passwords** are scrypt (stdlib), memory-hard, self-describing so the cost can
  be raised later without invalidating stored hashes.

Rotating the secret ends every session and invalidates every password-reset
link; stored password hashes are unaffected (they are salted, not keyed).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from functools import cached_property

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from jwt import PyJWK

#: scrypt cost. N=2**15, r=8 is 32 MiB and ~50 ms per hash on a laptop core --
#: OWASP's floor for scrypt. Stored in the hash, so raising it later is safe.
_SCRYPT_N = 2**15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_SCRYPT_PREFIX = "$scrypt$"

_P256_ORDER = int(
    "FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551", 16
)


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hkdf(secret: bytes, label: str, length: int = 32) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=length,
        salt=None,
        info=f"lemma-authcore:{label}".encode("ascii"),
    ).derive(secret)


@dataclass(frozen=True)
class RefreshTokenClaims:
    handle: str
    parent_hash2: str | None
    tenant_id: str


class CoreKeys:
    """Every key the embedded core uses, derived from one secret."""

    def __init__(self, secret: str) -> None:
        if len(secret) < 32:
            raise ValueError("AUTH_CORE_SECRET must be at least 32 characters")
        self._secret = secret.encode("utf-8")

    @cached_property
    def refresh_mac_key(self) -> bytes:
        return _hkdf(self._secret, "refresh-token-mac")

    @cached_property
    def lookup_key(self) -> bytes:
        """Keys stored token hashes, so a database dump alone matches nothing."""
        return _hkdf(self._secret, "token-lookup")

    @cached_property
    def signing_key(self) -> ec.EllipticCurvePrivateKey:
        scalar = int.from_bytes(_hkdf(self._secret, "access-token-es256", 48), "big")
        return ec.derive_private_key(scalar % (_P256_ORDER - 1) + 1, ec.SECP256R1())

    @cached_property
    def public_jwk(self) -> dict[str, str]:
        numbers = self.signing_key.public_key().public_numbers()
        x = numbers.x.to_bytes(32, "big")
        y = numbers.y.to_bytes(32, "big")
        kid = "d-" + hashlib.sha256(x + y).hexdigest()[:24]
        return {
            "kty": "EC",
            "crv": "P-256",
            "x": b64u(x),
            "y": b64u(y),
            "kid": kid,
            "alg": "ES256",
            "use": "sig",
        }

    @property
    def kid(self) -> str:
        return self.public_jwk["kid"]

    @cached_property
    def verification_key(self) -> PyJWK:
        return PyJWK(self.public_jwk)

    def lookup_hash(self, token: str) -> str:
        """The stored form of a bearer secret (reset token, link code)."""
        return hmac.new(self.lookup_key, token.encode("utf-8"), "sha256").hexdigest()

    def mint_refresh_token(
        self, handle: str, parent_hash2: str | None, tenant_id: str
    ) -> str:
        body = b64u(
            json.dumps(
                {
                    "h": handle,
                    "p": parent_hash2,
                    "t": tenant_id,
                    "n": b64u(secrets.token_bytes(32)),
                },
                separators=(",", ":"),
            ).encode("utf-8")
        )
        return f"{body}.{self._mac(body)}"

    def parse_refresh_token(self, token: str) -> RefreshTokenClaims | None:
        # A real token is base64url and ASCII; anything else is refused here
        # rather than raising from the ASCII-only MAC and comparison below.
        if not token.isascii():
            return None
        body, _, mac = token.partition(".")
        if not body or not mac or not hmac.compare_digest(mac, self._mac(body)):
            return None
        try:
            claims = json.loads(b64u_decode(body))
        except ValueError:
            return None
        handle = claims.get("h") if isinstance(claims, dict) else None
        if not isinstance(handle, str):
            return None
        parent = claims.get("p")
        tenant = claims.get("t")
        return RefreshTokenClaims(
            handle=handle,
            parent_hash2=parent if isinstance(parent, str) else None,
            tenant_id=tenant if isinstance(tenant, str) else "public",
        )

    def _mac(self, body: str) -> str:
        return b64u(
            hmac.new(self.refresh_mac_key, body.encode("ascii"), "sha256").digest()
        )


def refresh_hash1(refresh_token: str) -> str:
    """What the access token carries as ``refreshTokenHash1``."""
    return sha256_hex(refresh_token)


def refresh_hash2(refresh_token: str) -> str:
    """What the session row stores: one hash further than the access token."""
    return sha256_hex(refresh_hash1(refresh_token))


def hash_password(password: str) -> str:
    """Blocking (~50 ms): call through ``run_blocking``."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
    )
    return (
        f"{_SCRYPT_PREFIX}n={_SCRYPT_N},r={_SCRYPT_R},p={_SCRYPT_P}"
        f"${b64u(salt)}${b64u(digest)}"
    )


def verify_password(password: str, stored: str | None) -> bool:
    """Blocking (~50 ms): call through ``run_blocking``.

    A missing or unrecognised hash answers False after doing the same work as
    a real check, so "no such user" and "wrong password" take the same time.
    """
    parsed = _parse_scrypt(stored) if stored else None
    if parsed is None:
        hash_password(password)
        return False
    n, r, p, salt, expected = parsed
    actual = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=_SCRYPT_MAXMEM
    )
    return hmac.compare_digest(actual, expected)


def _parse_scrypt(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    if not stored.startswith(_SCRYPT_PREFIX):
        return None
    try:
        params, salt, digest = stored[len(_SCRYPT_PREFIX) :].split("$")
        values = dict(item.split("=") for item in params.split(","))
        return (
            int(values["n"]),
            int(values["r"]),
            int(values["p"]),
            b64u_decode(salt),
            b64u_decode(digest),
        )
    except KeyError, ValueError:
        return None
