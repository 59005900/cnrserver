import math
import unittest

import _path  # noqa: F401

from cnrserver.kbe.datatypes import BUILTIN_NAMES, TypeRegistry, decode_defs
from cnrserver.kbe.messages import (CLIENT_FIXED, FrameDecoder, Message, MessageTable, Protocol,
                                    encode_message)
from cnrserver.kbe.stream import Reader, StreamError, Writer

SAMPLES = {
    "INT8": [-128, -1, 0, 127],
    "UINT8": [0, 1, 255],
    "INT16": [-32768, 0, 32767],
    "UINT16": [0, 65535],
    "INT32": [-2**31, -5, 0, 2**31 - 1],
    "UINT32": [0, 200, 2**32 - 1],
    "INT64": [-2**63, 0, 2**63 - 1],
    "UINT64": [0, 2**64 - 1],
    "FLOAT": [0.0, -1.5, 3.25],
    "DOUBLE": [0.0, math.pi, -1e300],
    "STRING": ["", "kbengine", "1.0.0"],
    "UNICODE": ["", "Sakura 桜", "ñandú"],
    "BLOB": [b"", b"\x00\x01\xff" * 10],
    "PYTHON": [b"", b"pickle"],
    "PY_DICT": [b"x"],
    "PY_TUPLE": [b"x"],
    "PY_LIST": [b"x"],
    "MAILBOX": [b"\x01\x02"],
    "VECTOR2": [(1.0, -2.0)],
    "VECTOR3": [(1.0, 2.0, 3.5)],
    "VECTOR4": [(1.0, 2.0, 3.0, 4.0)],
}


def roundtrip(t, value):
    w = Writer()
    t.encode(w, value)
    data = w.getvalue()
    r = Reader(data)
    out = t.decode(r)
    assert r.eof(), f"{t}: {r.remaining()} bytes left"
    return out, data


class DataTypeTests(unittest.TestCase):
    def setUp(self):
        self.reg = TypeRegistry()

    def test_every_builtin_roundtrips(self):
        self.assertEqual(set(SAMPLES), set(BUILTIN_NAMES))
        for name, values in SAMPLES.items():
            t = self.reg.resolve(name)
            for v in values:
                out, _ = roundtrip(t, v)
                self.assertEqual(out, v, name)

    def test_builtin_uids_match_upstream_order(self):
        self.assertEqual(self.reg.resolve("UINT8").uid, 1)
        self.assertEqual(self.reg.resolve("UINT64").uid, 3)
        self.assertEqual(self.reg.resolve("UINT32").uid, 4)
        self.assertEqual(self.reg.resolve("STRING").uid, 9)
        self.assertEqual(self.reg.resolve("BLOB").uid, 18)
        self.assertEqual(self.reg.resolve("VECTOR4").uid, 21)

    def test_wire_bytes(self):
        self.assertEqual(roundtrip(self.reg.resolve("INT32"), -2)[1], b"\xfe\xff\xff\xff")
        self.assertEqual(roundtrip(self.reg.resolve("UINT16"), 0x1234)[1], b"\x34\x12")
        self.assertEqual(roundtrip(self.reg.resolve("STRING"), "ab")[1], b"ab\x00")
        self.assertEqual(roundtrip(self.reg.resolve("UNICODE"), "é")[1], b"\x02\x00\x00\x00\xc3\xa9")
        self.assertEqual(roundtrip(self.reg.resolve("BLOB"), b"xyz")[1], b"\x03\x00\x00\x00xyz")
        self.assertEqual(roundtrip(self.reg.resolve("FLOAT"), 1.0)[1], b"\x00\x00\x80\x3f")

    def test_string_is_ascii_like_the_client(self):
        out, data = roundtrip(self.reg.resolve("STRING"), "naïve")
        self.assertEqual(out, "na?ve")
        self.assertEqual(data, b"na?ve\x00")

    def test_array_and_nested(self):
        t = self.reg.resolve("ARRAY<UINT32>")
        self.assertIs(t, self.reg.resolve("ARRAY<UINT32>"))
        out, data = roundtrip(t, [1, 2, 3])
        self.assertEqual(out, [1, 2, 3])
        self.assertEqual(data[:4], b"\x03\x00\x00\x00")
        nested = self.reg.resolve("ARRAY<ARRAY<INT8>>")
        self.assertEqual(roundtrip(nested, [[1, -1], [], [5]])[0], [[1, -1], [], [5]])
        self.assertEqual(roundtrip(t, [])[0], [])

    def test_fixed_dict(self):
        t = self.reg.define_alias("GUILD", {"type": "FIXED_DICT", "implementedBy": "Guild.inst",
                                            "keys": [["id", "UINT64"], ["name", "UNICODE"],
                                                     ["members", "ARRAY<UINT64>"]]})
        v = {"id": 7, "name": "桜", "members": [1, 2]}
        self.assertEqual(roundtrip(t, v)[0], v)
        self.assertEqual(roundtrip(t, {"id": 1})[0], {"id": 1, "name": "", "members": []})
        arr = self.reg.resolve("ARRAY<GUILD>")
        self.assertEqual(roundtrip(arr, [v, v])[0], [v, v])

    def test_alias_of_base_type(self):
        t = self.reg.define_alias("AVATAR_ID", "UINT64")
        self.assertNotEqual(t.uid, self.reg.resolve("UINT64").uid)
        self.assertEqual(roundtrip(t, 99)[0], 99)

    def test_alias_table_roundtrip(self):
        self.reg.define_alias("ITEMS", "ARRAY<UINT32>")
        self.reg.define_alias("D", {"type": "FIXED_DICT", "keys": {"a": "INT8", "b": "STRING"}})
        w = Writer()
        self.reg.encode_defs(w)
        parsed = decode_defs(Reader(w.getvalue()))
        self.assertEqual(len(parsed), len(list(self.reg)))
        items = self.reg.resolve("ITEMS")
        self.assertEqual(parsed[items.uid], {"name": "ARRAY", "alias": "ITEMS", "of": self.reg.resolve("UINT32").uid})
        d = self.reg.resolve("D")
        self.assertEqual(parsed[d.uid]["keys"], [("a", self.reg.resolve("INT8").uid), ("b", self.reg.resolve("STRING").uid)])
        anon = self.reg.resolve("ARRAY<UINT32>")
        self.assertEqual(parsed[anon.uid]["alias"], f"Null_{anon.uid}")

    def test_range_errors(self):
        with self.assertRaises(StreamError):
            roundtrip(self.reg.resolve("UINT8"), 256)
        with self.assertRaises(StreamError):
            Reader(b"\x01").uint16()
        with self.assertRaises(StreamError):
            Reader(b"abc").string()


class FramingTests(unittest.TestCase):
    def setUp(self):
        self.table = MessageTable("test")
        self.var = Message(10, "Var", -1)
        self.fixed = Message(11, "Fixed", 4)
        self.empty = Message(12, "Empty", 0)
        for m in (self.var, self.fixed, self.empty):
            self.table.add(m)

    def test_encode(self):
        self.assertEqual(encode_message(self.var, b"ab"), b"\x0a\x00\x02\x00ab")
        self.assertEqual(encode_message(self.fixed, b"1234"), b"\x0b\x001234")
        self.assertEqual(encode_message(self.empty), b"\x0c\x00")
        with self.assertRaises(StreamError):
            encode_message(self.fixed, b"12")

    def test_extended_length(self):
        body = bytes(70000)
        data = encode_message(self.var, body)
        self.assertEqual(data[:8], b"\x0a\x00\xff\xff" + (70000).to_bytes(4, "little"))
        self.assertEqual(FrameDecoder(self.table).feed(data), [(self.var, body)])

    def test_stream_decoding_byte_by_byte(self):
        data = encode_message(self.var, b"hello") + encode_message(self.empty) + encode_message(self.fixed, b"wxyz")
        dec = FrameDecoder(self.table)
        got = []
        for i in range(len(data)):
            got += dec.feed(data[i:i + 1])
        self.assertEqual(got, [(self.var, b"hello"), (self.empty, b""), (self.fixed, b"wxyz")])

    def test_unknown_id(self):
        with self.assertRaises(StreamError):
            FrameDecoder(self.table).feed(b"\x63\x00")


class TableTests(unittest.TestCase):
    def test_shipped_table_loads_and_honours_client_fixed_ids(self):
        proto = Protocol.load()
        for name, mid in CLIENT_FIXED.items():
            table = getattr(proto, name.split("_", 1)[0].lower())
            self.assertEqual(table[name].id, mid)
        for name in ("Loginapp_login", "Loginapp_importServerErrorsDescr", "Loginapp_onClientActiveTick"):
            self.assertIn(name, proto.loginapp)
        for name in ("Baseapp_loginBaseapp", "Base_onRemoteMethodCall", "Baseapp_onClientActiveTick"):
            self.assertIn(name, proto.baseapp)
        for name in ("Client_onLoginSuccessfully", "Client_onCreatedProxies", "Client_onRemoteMethodCall",
                     "Client_onUpdatePropertys", "Client_onImportClientEntityDef",
                     "Client_onImportServerErrorsDescr", "Client_onAppActiveTickCB"):
            self.assertIn(name, proto.client)
        self.assertEqual(proto.client["Client_onCreatedProxies"].arg_type_ids, [5, 8, 1])
        self.assertEqual(proto.client["Client_onAppActiveTickCB"].length, 0)
        self.assertEqual(proto.baseapp["Base_onRemoteMethodCall"].id, 301)


if __name__ == "__main__":
    unittest.main()
