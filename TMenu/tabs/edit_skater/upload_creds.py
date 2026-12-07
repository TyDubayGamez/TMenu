"""upload_creds.py
The built-in account the TEXTURE UPLOADING subtab signs in with."""

import base64
import hashlib
import hmac
import json
import os


class CredentialsError(Exception):
    pass


# ---- key pieces (joined and hashed at run time) ----------------------------
_P1 = bytes([0x73, 0x6B, 0x38, 0x33, 0x2D, 0x74, 0x65, 0x78])
_P2 = bytes(b ^ 0x5A for b in b"\x28\x2f\x3b\x23\x2c\x27\x37\x2a")
_P3 = "-up-".encode("ascii")
_P4 = bytes(reversed(b"\x33\x73\x39\x45\x6c\x6b\x31\x4d"))


def _keys():
    base = hashlib.sha256(b"".join((_P1, _P2, _P3, _P4))).digest()
    return (hashlib.sha256(b"enc" + base).digest(),
            hashlib.sha256(b"mac" + base).digest())


def _stream(key, nonce, n):
    """Stream."""
    out, counter = bytearray(), 0
    while len(out) < n:
        out += hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        counter += 1
    return bytes(out[:n])


def encrypt_payload(data: dict) -> str:
    """dict -> blob text (used by tools/make_upload_creds.py)."""
    enc, mac = _keys()
    plain = json.dumps(data, separators=(",", ":")).encode("utf-8")
    nonce = os.urandom(16)
    ct = bytes(a ^ b for a, b in zip(plain, _stream(enc, nonce, len(plain))))
    tag = hmac.new(mac, nonce + ct, hashlib.sha256).digest()
    return base64.b85encode(nonce + tag + ct).decode("ascii")


def decrypt_payload(blob: str) -> dict:
    """Decrypt payload."""
    enc, mac = _keys()
    try:
        raw = base64.b85decode("".join(blob.split()))
        nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
    except Exception:
        raise CredentialsError("The built-in uploader account data is damaged.")
    good = hmac.new(mac, nonce + ct, hashlib.sha256).digest()
    if len(raw) < 49 or not hmac.compare_digest(tag, good):
        raise CredentialsError("The built-in uploader account data was changed or is damaged, "
                               "so the uploader is disabled. Reinstall TMenu.")
    plain = bytes(a ^ b for a, b in zip(ct, _stream(enc, nonce, len(ct))))
    return json.loads(plain.decode("utf-8"))


_cache = {}


def load() -> dict:
    """The decrypted account: npid, password, token, rpcn, blaze, upload, region.
    Raises CredentialsError if the blob is missing or has been modified."""
    if not _cache:
        if not _BLOB.strip():
            raise CredentialsError("No uploader account has been built into this copy of TMenu.")
        _cache.update(decrypt_payload(_BLOB))
    return dict(_cache)


_BLOB = """
3#j^ycTErKHvXh`!26rw6#Cv^OBdL@Ksij4up-k;flwUw9@*os!WXb0-a^=z0L&aqqJP}_WGrcq5
>!v<COxqSANgsoPeh=2pIJ)PSvt|HlIUekn!Ebq#dW_`GH6_#5nM45lPxpasf;aoIGtq<+UO@yhQ
RNoG^5&ZVqt8Z%Zo-hbc9)LjBfTbKlh&k^*-QBlULf4dT8eubswJ3e@&zVq0@l!Q+iu);ZpFZFeM
(UVxj#4o1gGZj;uVY+tf4MSiR_xg8SGNy}SQE8D?@>TR?44c!xnHn<Y23Vw7EHV&9+`32=($*g7R
Z{fE5v=0QBN5A^WXG3nC63AaTh`E8dmMM4L$YC+CZ-h|*HAlj?G4{l@z_TnAZs**(J;brp
"""
