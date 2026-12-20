# Legacy Photon payloads lack integrity protection. Use only on trusted networks.
import hashlib
import secrets

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .protocol16 import ProtocolError


PRIME = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74"
    "020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B302B0A6DF25F1437"
    "4FE1356D6D51C245E485B576625E7EC6F44C42E9A63A3620FFFFFFFFFFFFFFFF", 16)
GENERATOR = 22


def _bytes(n: int) -> bytes:
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


class PayloadCipher:
    def __init__(self, shared: int):
        key = hashlib.sha256(_bytes(shared)).digest()
        self.cipher = Cipher(algorithms.AES(key), modes.CBC(bytes(16)))

    @classmethod
    def accept(cls, public: bytes) -> tuple[bytes, "PayloadCipher"]:
        if not isinstance(public, bytes) or not 1 <= len(public) <= 96:
            raise ProtocolError("invalid Photon public key")
        n = int.from_bytes(public, "big")
        if not 1 < n < PRIME - 1:
            raise ProtocolError("invalid Photon public key")
        secret = secrets.randbits(256) | (1 << 255)
        return _bytes(pow(GENERATOR, secret, PRIME)), cls(pow(n, secret, PRIME))

    def encrypt(self, frame: bytes) -> bytes:
        pad = padding.PKCS7(128).padder()
        enc = self.cipher.encryptor()
        body = enc.update(pad.update(frame[2:]) + pad.finalize()) + enc.finalize()
        return bytes((frame[0], frame[1] | 0x80)) + body

    def decrypt(self, frame: bytes) -> bytes:
        dec = self.cipher.decryptor()
        unpad = padding.PKCS7(128).unpadder()
        try:
            body = unpad.update(dec.update(frame[2:]) + dec.finalize()) + unpad.finalize()
        except ValueError:
            raise ProtocolError("invalid encrypted payload") from None
        return bytes((frame[0], frame[1] & 0x7F)) + body
