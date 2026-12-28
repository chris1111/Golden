"""Throwaway keys wrapped the way Apple wraps an image's key (HPKE, RFC 9180), made with the cryptography package."""
import base64
import json
import os
import struct

from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand

KEM, SUITE = b'KEM\0\x10', b'HPKE\0\x10\0\x01\0\x02'


def extract(suite, salt, label, data):
    h = hmac.HMAC(salt or bytes(32), hashes.SHA256())
    h.update(b'HPKE-v1' + suite + label + data)
    return h.finalize()


def expand(suite, prk, label, info, size):
    return HKDFExpand(hashes.SHA256(), size, struct.pack('>H', size) + b'HPKE-v1' + suite + label + info).derive(prk)


def public(key):
    return key.public_key().public_bytes(serialization.Encoding.X962,
                                         serialization.PublicFormat.UncompressedPoint)


def make(count=20):
    out = []
    for _ in range(count):
        receiver, sender = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
        shared = extract(KEM, b'', b'eae_prk', sender.exchange(ec.ECDH(), receiver.public_key()))
        shared = expand(KEM, shared, b'shared_secret', public(sender) + public(receiver), 32)
        context = b'\0' + extract(SUITE, b'', b'psk_id_hash', b'') + extract(SUITE, b'', b'info_hash', b'')
        secret = extract(SUITE, shared, b'secret', b'')
        key = os.urandom(32)
        wrapped = AESGCM(expand(SUITE, secret, b'key', context, 32)).encrypt(
            expand(SUITE, secret, b'base_nonce', context, 12), key, b'')
        out.append(dict(
            pem=receiver.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()).decode(),
            resp=json.dumps({'enc-request': base64.b64encode(public(sender)).decode(),
                             'wrapped-key': base64.b64encode(wrapped).decode()}), key=key.hex()))
    return out
