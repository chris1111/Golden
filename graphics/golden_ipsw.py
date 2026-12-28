"""Reads one member of the macOS 27 image kept on a Stambha stick, and opens Apple's encrypted disk images (AEA).

The stick holds the whole IPSW as stela/install/BUILD/ipsw.000, ipsw.001, ... beside payload.json, which also has the
public key files Apple's server gives for the encrypted members.
"""
import base64
import hashlib
import hmac
import io
import json
import re
import struct


class Pieces(io.RawIOBase):
    """Files that follow each other, as one."""

    def __init__(self, paths):
        self.parts, self.size, self.at = [], 0, 0
        for path in paths:
            f = open(path, 'rb')
            length = f.seek(0, 2)
            self.parts.append((self.size, length, f))
            self.size += length

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = max(0, offset + (0, self.at, self.size)[whence])
        return self.at

    def readinto(self, buffer):
        view, done = memoryview(buffer), 0
        for start, length, f in self.parts:
            if done < len(view) and start <= self.at < start + length:
                f.seek(self.at - start)
                data = f.read(min(len(view) - done, start + length - self.at))
                view[done:done + len(data)] = data
                done += len(data)
                self.at += len(data)
        return done

    def close(self):
        for _, _, f in self.parts:
            f.close()
        super().close()


def pieces(folder):
    """The pieces the manifest in FOLDER names, each with its declared size."""
    manifest = json.loads((folder / 'payload.json').read_text())
    if manifest.get('kind') != 'stela_restore_payload':
        raise ValueError('%s is not a Stambha installer' % folder)
    layout = manifest['layout']
    if layout.get('kind') != 'pieces':
        raise ValueError('this stick does not hold macOS 27 itself, it downloads it (%s)' % layout.get('kind'))
    paths = []
    for i, piece in enumerate(layout['pieces']):
        path = folder / ('ipsw.%03d' % i)
        if not path.is_file() or path.stat().st_size != piece['bytes']:
            raise ValueError('%s is missing or incomplete' % path)
        paths.append(path)
    return manifest, paths


def auth_data(stream):
    """{name: value} of the readable part of an AEA archive at the start of STREAM; None when it is not one."""
    head = stream.read(12)
    if head[:4] != b'AEA1':
        return None
    data, found, at = stream.read(struct.unpack('<I', head[8:12])[0]), {}, 0
    while at < len(data):
        length, = struct.unpack_from('<I', data, at)
        if length < 6 or at + length > len(data):
            raise ValueError('the archive header is damaged')
        name, _, value = data[at + 4:at + length].partition(b'\0')
        found[name.decode()] = value
        at += length
    return found


# --- HPKE, base mode: DHKEM(P-256, HKDF-SHA256), HKDF-SHA256, AES-256-GCM (RFC 9180), no info, no associated data
P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
KEM = b'KEM\x00\x10'
SUITE = b'HPKE\x00\x10\x00\x01\x00\x02'


def add(p, q):
    if p is None or q is None:
        return q if p is None else p
    if p[0] == q[0]:
        if (p[1] + q[1]) % P == 0:
            return None
        slope = (3 * p[0] * p[0] - 3) * pow(2 * p[1], P - 2, P)
    else:
        slope = (q[1] - p[1]) * pow(q[0] - p[0], P - 2, P)
    x = (slope * slope - p[0] - q[0]) % P
    return x, (slope * (p[0] - x) - p[1]) % P


def multiply(k, point):
    out = None
    while k:
        if k & 1:
            out = add(out, point)
        point, k = add(point, point), k >> 1
    return out


def encode(point):
    return b'\x04' + point[0].to_bytes(32, 'big') + point[1].to_bytes(32, 'big')


def mac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def extract(suite, salt, label, data):
    return mac(salt or bytes(32), b'HPKE-v1' + suite + label + data)


def expand(suite, prk, label, info, size):
    info, out, block, n = struct.pack('>H', size) + b'HPKE-v1' + suite + label + info, b'', b'', 1
    while len(out) < size:
        block = mac(prk, block + info + bytes([n]))
        out, n = out + block, n + 1
    return out[:size]


def times(a):
    return ((a << 1) ^ 0x11B if a & 0x80 else a << 1) & 0xFF


def sbox():
    table, p, q = [0x63] * 256, 1, 1
    while True:
        p = p ^ times(p)
        for shift in (1, 2, 4):
            q ^= q << shift & 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q
        for turn in (1, 2, 3, 4):
            x ^= (q << turn | q >> 8 - turn) & 0xFF
        table[p] = x ^ 0x63
        if p == 1:
            return table


SBOX = sbox()


def aes256(key, block):
    words, rcon = [list(key[i:i + 4]) for i in range(0, 32, 4)], 1
    for i in range(8, 60):
        word = list(words[-1])
        if i % 8 == 0:
            word = [SBOX[b] for b in word[1:] + word[:1]]
            word[0] ^= rcon
            rcon = times(rcon)
        elif i % 8 == 4:
            word = [SBOX[b] for b in word]
        words.append([a ^ b for a, b in zip(word, words[i - 8])])
    keys = [sum(words[i:i + 4], []) for i in range(0, 60, 4)]
    state = [a ^ b for a, b in zip(block, keys[0])]
    for turn in range(1, 15):
        state = [SBOX[state[(i + 4 * (i % 4)) % 16]] for i in range(16)]
        if turn < 14:
            mixed = []
            for c in range(0, 16, 4):
                col = state[c:c + 4]
                every = col[0] ^ col[1] ^ col[2] ^ col[3]
                mixed += [col[i] ^ every ^ times(col[i] ^ col[(i + 1) % 4]) for i in range(4)]
            state = mixed
        state = [a ^ b for a, b in zip(state, keys[turn])]
    return bytes(state)


def gcm_open(key, nonce, sealed):
    text, tag = sealed[:-16], sealed[-16:]
    h, y = int.from_bytes(aes256(key, bytes(16)), 'big'), 0
    padded = text + bytes(-len(text) % 16) + struct.pack('>QQ', 0, len(text) * 8)
    for i in range(0, len(padded), 16):
        y, v, z = y ^ int.from_bytes(padded[i:i + 16], 'big'), h, 0
        for bit in range(127, -1, -1):
            if y >> bit & 1:
                z ^= v
            v = v >> 1 ^ (0xE1 << 120 if v & 1 else 0)
        y = z
    if not hmac.compare_digest(y.to_bytes(16, 'big'), bytes(a ^ b for a, b in zip(
            tag, aes256(key, nonce + b'\0\0\0\1')))):
        raise ValueError('the key does not open this archive')
    out = b''
    for i in range(0, len(text), 16):
        out += bytes(a ^ b for a, b in zip(text[i:i + 16], aes256(key, nonce + struct.pack('>I', 2 + i // 16))))
    return out


def hpke_open(secret, sender, sealed):
    x, y = int.from_bytes(sender[1:33], 'big'), int.from_bytes(sender[33:], 'big')
    if len(sender) != 65 or sender[0] != 4 or (y * y - x * x * x + 3 * x - B) % P:
        raise ValueError('the archive key is damaged')
    shared = multiply(secret, (x, y))[0].to_bytes(32, 'big')
    context = sender + encode(multiply(secret, G))
    shared = expand(KEM, extract(KEM, b'', b'eae_prk', shared), b'shared_secret', context, 32)
    context = b'\0' + extract(SUITE, b'', b'psk_id_hash', b'') + extract(SUITE, b'', b'info_hash', b'')
    prk = extract(SUITE, shared, b'secret', b'')
    return gcm_open(expand(SUITE, prk, b'key', context, 32), expand(SUITE, prk, b'base_nonce', context, 12), sealed)


def archive_key(fields, pem):
    """The 32-byte key of an AEA archive with the header FIELDS, from the key file PEM Apple publishes for it."""
    body = base64.b64decode(re.sub(r'-----[^-]*-----|\s', '', pem))
    at = body.find(b'\x02\x01\x01\x04\x20')     # ECPrivateKey: version 1, then the 32-byte key
    if at < 0:
        raise ValueError('the key file of this archive is not a P-256 key')
    wrapped = json.loads(fields['com.apple.wkms.fcs-response'])
    key = hpke_open(int.from_bytes(body[at + 5:at + 37], 'big'), base64.b64decode(wrapped['enc-request']),
                    base64.b64decode(wrapped['wrapped-key']))
    if len(key) != 32:
        raise ValueError('unexpected archive key')
    return key
