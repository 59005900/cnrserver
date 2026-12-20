import unittest

import _path  # noqa: F401

from cnrserver.kbe.config import KBEConfig
from cnrserver.kbe.entitydef import ED_FLAGS, EntityDefs, parse_payload
from cnrserver.kbe.stream import Reader, StreamError, Writer

SAMPLE = {
    "types": {"IDS": "ARRAY<UINT32>",
              "INFO": {"type": "FIXED_DICT", "keys": [["id", "UINT64"], ["name", "UNICODE"]]}},
    "entities": [{
        "name": "Avatar",
        "utype": 1,
        "properties": [{"name": "coins", "type": "INT32"},
                       {"name": "introduction", "type": "UNICODE", "flags": "OWN_CLIENT", "utype": 10}],
        "client_methods": [{"name": "onBuySystemSkinResult", "args": ["INT32", "UINT32"]},
                           {"name": "onInfo", "args": ["INFO", "IDS", "BLOB"]}],
        "base_methods": [{"name": "reqBuySystemSkin", "args": [{"name": "skinId", "type": "UINT32"}]},
                         {"name": "reqBuySystemItemGroup", "args": ["IDS", "IDS", "IDS", "IDS"], "utype": 7}],
    }],
}


class EntityDefTests(unittest.TestCase):
    def test_payload_parses_like_the_client(self):
        defs = EntityDefs.from_dict(SAMPLE)
        parsed = parse_payload(defs.payload())
        av = parsed["entities"]["Avatar"]
        self.assertEqual(av["utype"], 1)
        self.assertEqual([(p["name"], p["utype"], p["alias"]) for p in av["properties"][:3]],
                         [("position", 40000, 0), ("direction", 40001, 1), ("spaceID", 40002, 2)])
        coins, intro = av["properties"][3:]
        self.assertEqual((coins["name"], coins["utype"], coins["alias"]), ("coins", 11, -1))
        self.assertEqual((intro["utype"], intro["flags"]), (10, ED_FLAGS["OWN_CLIENT"]))
        self.assertEqual(parsed["types"][coins["type"]]["name"], "INT32")
        self.assertEqual([m["name"] for m in av["client_methods"]], ["onBuySystemSkinResult", "onInfo"])
        self.assertEqual([(m["name"], m["utype"]) for m in av["base_methods"]],
                         [("reqBuySystemSkin", 8), ("reqBuySystemItemGroup", 7)])
        info_uid = av["client_methods"][1]["args"][0]
        self.assertEqual(parsed["types"][info_uid]["name"], "FIXED_DICT")
        self.assertEqual(parsed["types"][info_uid]["alias"], "INFO")

    def test_exact_bytes_of_a_minimal_module(self):
        defs = EntityDefs.from_dict({"entities": [{"name": "E", "utype": 2,
                                                   "client_methods": [{"name": "m", "args": ["UINT8"], "utype": 1}]}]})
        body = defs.payload()
        r = Reader(body)
        r.raw(2)
        for _ in range(21):
            r.uint16(); r.string(); r.string()
        rest = r.rest()
        expect = (Writer().string("E").uint16(2).uint16(3).uint16(1).uint16(0).uint16(0)
                  .uint16(40000).uint32(4).int16(0).string("position").string("").uint16(20)
                  .uint16(40001).uint32(4).int16(1).string("direction").string("").uint16(20)
                  .uint16(40002).uint32(2).int16(2).string("spaceID").string("").uint16(4)
                  .uint16(1).int16(-1).string("m").uint8(1).uint16(1)).getvalue()
        self.assertEqual(rest, expect)

    def test_alias_rules_follow_the_client(self):
        plain = EntityDefs.from_dict(SAMPLE)["Avatar"]
        self.assertFalse(plain.use_property_alias)
        self.assertFalse(plain.use_method_alias)
        aliased = dict(SAMPLE, entities=[dict(SAMPLE["entities"][0], alias=True)])
        ent = EntityDefs.from_dict(aliased)["Avatar"]
        self.assertTrue(ent.use_property_alias and ent.use_method_alias)
        self.assertEqual([p.alias for p in ent.properties], [3, 4])
        body = ent.encode_client_call(5, "onBuySystemSkinResult", [200, 9])
        self.assertEqual(body, Writer().int32(5).uint8(0).int32(200).uint32(9).getvalue())
        bare = EntityDefs.from_dict({"entities": [{"name": "X"}]})["X"]
        self.assertTrue(bare.use_property_alias)

    def test_call_codecs(self):
        ent = EntityDefs.from_dict(SAMPLE)["Avatar"]
        body = ent.encode_client_call(3, "onInfo", [{"id": 1, "name": "a"}, [1, 2], b"\x09"])
        r = Reader(body)
        self.assertEqual((r.int32(), r.uint16()), (3, ent.client_by_name["onInfo"].utype))
        upd = ent.encode_property_update(3, {"coins": 50})
        self.assertEqual(upd, Writer().int32(3).uint16(11).int32(50).getvalue())
        call = Writer().int32(3).uint16(7)
        for ids in ([1], [], [2, 3], [4]):
            call.uint32(len(ids))
            for i in ids:
                call.uint32(i)
        eid, m, args = ent.decode_base_call(call.getvalue())
        self.assertEqual((eid, m.name, args), (3, "reqBuySystemItemGroup", [[1], [], [2, 3], [4]]))
        with self.assertRaises(StreamError):
            ent.decode_base_call(call.getvalue() + b"\x00")
        with self.assertRaises(KeyError):
            ent.decode_base_call(Writer().int32(3).uint16(999).getvalue())

    def test_shipped_avatar_def(self):
        defs = EntityDefs.from_files(KBEConfig().entity_defs)
        av = defs["Avatar"]
        self.assertEqual(len(av.base_methods), 77)
        self.assertGreaterEqual(len(av.client_methods), 90)
        self.assertIn("reqMatch", av.base_by_name)
        self.assertIn("reqModifyIntroduction", av.base_by_name)
        self.assertEqual(av.props_by_name["coins"].type.name, "INT32")
        self.assertIn("onConnectInitSuccessNew", av.client_by_name)
        m = av.client_by_name["onConnectInitSuccessNew"]
        self.assertEqual([t.name for t in m.args], ["UINT64", "UINT64", "BLOB", "BLOB"])
        sakura = av.client_by_name["onSyncSakuraFestival2019"]
        self.assertEqual([t.name for t in sakura.args], ["UINT32"] * 4)
        self.assertEqual(len({m.utype for m in av.base_methods}), 77)
        parse_payload(defs.payload())
        self.assertEqual(len(defs.digest()), 32)


if __name__ == "__main__":
    unittest.main()
