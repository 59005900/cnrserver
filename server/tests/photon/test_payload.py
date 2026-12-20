import asyncio
import hashlib
import unittest

import _path  # noqa: F401
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from cnrserver.photon.client import PhotonClient
from cnrserver.photon.codes import Err, Ev, Op, P
from cnrserver.photon.payload import PRIME, PayloadCipher
from cnrserver.photon.protocol16 import OperationRequest, ProtocolError
from cnrserver.photon.server import PhotonServer
from test_flow import APP_ID, APP_VERSION, test_config as loopback_config


class EncryptedClient(PhotonClient):
    aes = None

    async def exchange(self, exponent):
        public = pow(22, exponent, PRIME)
        key = public.to_bytes((public.bit_length() + 7) // 8, "big")
        req = OperationRequest(0, {1: key})
        self.send_raw(self.envelope.encode_request(req, internal=True))
        reply = await asyncio.wait_for(self.internal.get(), 2)
        assert reply.code == 0 and reply.return_code == 0
        shared = pow(int.from_bytes(reply.params[1], "big"), exponent, PRIME)
        digest = hashlib.sha256(shared.to_bytes(96, "big").lstrip(b"\0")).digest()
        self.aes = Cipher(algorithms.AES(digest), modes.CBC(bytes(16)))

    def send_op(self, code, params=None, reliable=True, channel=0):
        plain = self.envelope.encode_request(OperationRequest(code, params or {}))[2:]
        n = 16 - len(plain) % 16
        enc = self.aes.encryptor()
        self.send_raw(b"\xf3\x82" + enc.update(plain + bytes([n]) * n) + enc.finalize(), reliable, channel)

    def _on_message(self, data):
        if self.aes and data[1] != 7:
            assert data[1] in (0x83, 0x84)
            dec = self.aes.decryptor()
            body = dec.update(data[2:]) + dec.finalize()
            n = body[-1]
            assert 0 < n <= 16 and body[-n:] == bytes([n]) * n
            data = bytes((0xf3, data[1] - 128)) + body[:-n]
        super()._on_message(data)


class Encryption(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = PhotonServer(loopback_config())
        await self.server.start()
        self.addAsyncCleanup(self.server.stop)

    async def run_flow(self, transport):
        peers = []
        for i in [3, 0x9123456789ABCDEF1234567890123456789ABCDE]:
            c = EncryptedClient(transport)
            await c.connect("127.0.0.1", self.server.ports["master", transport])
            self.addAsyncCleanup(c.close)
            await c.exchange(i)
            resp = await c.request(Op.AUTHENTICATE, {P.APP_VERSION: APP_VERSION, P.APPLICATION_ID: APP_ID,
                                                   P.USER_ID: str(i)})
            self.assertEqual(resp.return_code, 0)
            self.assertIn(P.SECRET, resp.params)
            peers.append(c)
        for c in peers:
            self.assertEqual((await c.request(Op.JOIN_LOBBY)).return_code, 0)
            self.assertEqual((await c.next_event(Ev.GAME_LIST)).params[P.GAME_LIST], {})

    async def test_tcp(self):
        await self.run_flow("tcp")

    async def test_udp(self):
        await self.run_flow("udp")

    async def test_invalid_key_then_valid(self):
        c = EncryptedClient()
        await c.connect("127.0.0.1", self.server.ports["master", "tcp"])
        self.addAsyncCleanup(c.close)
        c.send_raw(c.envelope.encode_request(OperationRequest(0, {1: b"\x01"}), internal=True))
        self.assertEqual((await asyncio.wait_for(c.internal.get(), 2)).return_code, Err.INVALID_OPERATION)
        await c.exchange(12345)
        self.assertEqual((await c.request(Op.AUTHENTICATE)).return_code, 0)

    def test_constants_and_invalid_payloads(self):
        self.assertEqual(hashlib.sha1(PRIME.to_bytes(96, "big")).hexdigest(),
                         "4989e5469b40416dc5afb739c747e32b40cc5c77")
        for key in [None, b"", b"\x00", b"\x01", b"\xff" * 96, b"x" * 97, (PRIME - 1).to_bytes(96, "big")]:
            with self.assertRaises(ProtocolError):
                PayloadCipher.accept(key)
        with self.assertRaises(ProtocolError):
            PayloadCipher(42).decrypt(b"\xf3\x82short")
