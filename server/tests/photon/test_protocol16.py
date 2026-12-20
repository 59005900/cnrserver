import struct
import unittest

import _path  # noqa: F401

from cnrserver.photon.customtypes import PhotonPlayerRef, Quaternion, Vector2, Vector3
from cnrserver.photon.envelope import Envelope, InitRequest, build_init
from cnrserver.photon.protocol16 import (T_BOOLEAN, T_CUSTOM, T_DICTIONARY, T_FLOAT, T_HASHTABLE, T_INTEGER,
                                        T_STRING, Byte, CustomData, Dictionary, Double, EventData, IntArray,
                                        Long, OperationRequest, OperationResponse, Protocol16, ProtocolError,
                                        Raw, Short, StringArray, TypedArray, T_ARRAY, T_BYTE_ARRAY)

C = Protocol16()


def rt(v):
    data = C.encode(v)
    back = C.decode(data)
    return data, back


class RoundTrip(unittest.TestCase):
    def check(self, v, code=None):
        data, back = rt(v)
        self.assertEqual(back, v)
        self.assertEqual(type(back), type(v))
        self.assertEqual(C.encode(back), data, "re-encoding must be byte identical")
        if code is not None:
            self.assertEqual(data[0], code)
        return data

    def test_scalars(self):
        self.assertEqual(C.encode(None), b"*")
        self.assertIsNone(C.decode(b"*"))
        self.assertEqual(self.check(True), b"o\x01")
        self.assertEqual(self.check(Byte(200)), b"b\xc8")
        self.assertEqual(self.check(Short(-2)), b"k\xff\xfe")
        self.assertEqual(self.check(123456), b"i" + struct.pack(">i", 123456))
        self.assertEqual(self.check(Long(-(2 ** 40))), b"l" + struct.pack(">q", -(2 ** 40)))
        self.assertEqual(self.check(1.5), b"f" + struct.pack(">f", 1.5))
        self.assertEqual(self.check(Double(0.1)), b"d" + struct.pack(">d", 0.1))
        self.assertEqual(C.encode(2 ** 40)[0], ord("l"))

    def test_strings_and_arrays(self):
        self.assertEqual(self.check("héllo"), b"s\x00\x06" + "héllo".encode())
        self.check("")
        self.assertEqual(self.check(b"\x00\x01\x02"), b"x\x00\x00\x00\x03\x00\x01\x02")
        self.assertEqual(self.check(IntArray([1, -1])), b"n\x00\x00\x00\x02\x00\x00\x00\x01\xff\xff\xff\xff")
        self.assertEqual(self.check(StringArray(["a", "bc"])), b"a\x00\x02\x00\x01a\x00\x02bc")
        self.check([1, "x", None, Byte(3), [True]], ord("z"))

    def test_typed_arrays(self):
        self.check(TypedArray(T_FLOAT, [1.0, 2.5]))
        self.check(TypedArray(T_BOOLEAN, [True, False]))
        self.check(TypedArray(T_STRING, ["a"]))
        self.check(TypedArray(T_BYTE_ARRAY, [b"ab", b""]))
        self.check(TypedArray(T_ARRAY, [TypedArray(T_INTEGER, [1, 2]), TypedArray(T_INTEGER, [3])]))
        self.check(TypedArray(T_HASHTABLE, [{"a": 1}, {Byte(1): None}]))
        self.check(TypedArray(T_CUSTOM, [Vector3(1, 2, 3), Vector3(4, 5, 6)], custom_code=ord("V")))
        d1 = Dictionary(T_STRING, T_INTEGER, {"a": 1})
        self.check(TypedArray(T_DICTIONARY, [d1, Dictionary(T_STRING, T_INTEGER, {"b": 2})],
                              dict_header=(T_STRING, T_INTEGER, None)))
        self.assertEqual(C.encode(TypedArray(T_INTEGER, [7])), b"y\x00\x01i\x00\x00\x00\x07")

    def test_hashtable(self):
        h = {Byte(255): Byte(12), Byte(253): True, "mode": 9, 3: "int key", "nested": {"k": [1.0]}}
        self.check(h, ord("h"))
        self.assertEqual(C.encode({"a": 1}), b"h\x00\x01s\x00\x01ai\x00\x00\x00\x01")

    def test_dictionary(self):
        self.check(Dictionary(T_STRING, T_INTEGER, {"a": 1, "b": 2}), ord("D"))
        self.check(Dictionary(0, 0, {1: "x", "y": None}))
        self.check(Dictionary(T_INTEGER, T_DICTIONARY, {1: Dictionary(T_STRING, T_STRING, {"a": "b"})},
                              value_header=(T_STRING, T_STRING, None)))
        self.assertEqual(C.encode(Dictionary(T_STRING, T_INTEGER, {"a": 1})),
                         b"Dsi\x00\x01\x00\x01a\x00\x00\x00\x01")

    def test_custom_types(self):
        self.assertEqual(self.check(Vector3(1, 2, 3)), b"cV\x00\x0c" + struct.pack(">3f", 1, 2, 3))
        self.check(Vector2(0.5, -1))
        q = Quaternion(0.1, 0.2, 0.3, 0.9)
        data = C.encode(q)
        self.assertEqual(data[4:8], struct.pack(">f", 0.9))
        back = C.decode(data)
        self.assertAlmostEqual(back.w, 0.9, places=6)
        self.assertEqual(self.check(PhotonPlayerRef(7)), b"cP\x00\x04\x00\x00\x00\x07")
        self.check(CustomData(200, b"\x01\x02"))

    def test_messages(self):
        req = OperationRequest(253, {244: Byte(200), 245: {Byte(0): 1001, Byte(5): Byte(3)}, 247: Byte(4)})
        self.check(req, ord("q"))
        resp = OperationResponse(226, -2, "nope", {254: 1})
        self.check(resp, ord("p"))
        self.check(OperationResponse(226, 0, None, {}))
        self.check(EventData(255, {254: 1, 252: IntArray([1, 2])}), ord("e"))

    def test_raw_passthrough(self):
        inner = C.encode({"x": Vector3(1, 1, 1)})
        self.assertEqual(C.encode(Raw(inner)), inner)
        ev = EventData(200, {245: Raw(inner), 254: 3})
        out = bytearray()
        C.write_event(out, ev)
        self.assertIn(inner, bytes(out))

    def test_errors(self):
        with self.assertRaises(ProtocolError):
            C.decode(b"s\x00\x05ab")
        with self.assertRaises(ProtocolError):
            C.decode(b"\x01")
        with self.assertRaises(ProtocolError):
            C.encode(object())


class EnvelopeTests(unittest.TestCase):
    def test_request_roundtrip_keeps_raw(self):
        env = Envelope(C)
        data = env.encode_request(OperationRequest(253, {244: Byte(1), 245: [1, "a"]}))
        self.assertEqual(data[:3], b"\xf3\x02\xfd")
        msg = env.decode(data)
        self.assertEqual(msg.body.params[245], [1, "a"])
        self.assertEqual(msg.body.raw[245], C.encode([1, "a"]))

    def test_init(self):
        init = InitRequest.parse(build_init("48afcb98-1b5d-402b-8b7d-6390326ee4b7"))
        self.assertEqual(init.app_id, "48afcb98-1b5d-402b-8b7d-6390326e")
        self.assertEqual(len(init.raw), 41)


if __name__ == "__main__":
    unittest.main()
