from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any, Callable

T_UNKNOWN = 0
T_NULL = 42
T_DICTIONARY = 68
T_STRING_ARRAY = 97
T_BYTE = 98
T_CUSTOM = 99
T_DOUBLE = 100
T_EVENT_DATA = 101
T_FLOAT = 102
T_HASHTABLE = 104
T_INTEGER = 105
T_SHORT = 107
T_LONG = 108
T_INT_ARRAY = 110
T_BOOLEAN = 111
T_OP_RESPONSE = 112
T_OP_REQUEST = 113
T_STRING = 115
T_BYTE_ARRAY = 120
T_ARRAY = 121
T_OBJECT_ARRAY = 122


class ProtocolError(ValueError):
    pass


class Byte(int):
    def __new__(cls, v: int = 0):
        v = int(v)
        if not 0 <= v <= 255:
            raise ValueError(f"byte out of range: {v}")
        return super().__new__(cls, v)

    def __repr__(self) -> str:
        return f"Byte({int(self)})"


class Short(int):
    def __new__(cls, v: int = 0):
        v = int(v)
        if not -32768 <= v <= 32767:
            raise ValueError(f"short out of range: {v}")
        return super().__new__(cls, v)

    def __repr__(self) -> str:
        return f"Short({int(self)})"


class Long(int):
    def __repr__(self) -> str:
        return f"Long({int(self)})"


class Double(float):
    def __repr__(self) -> str:
        return f"Double({float(self)!r})"


class IntArray(list):
    pass


class StringArray(list):
    pass


class TypedArray(list):
    def __init__(self, elem_type: int, items=(), custom_code: int | None = None,
                 dict_header: tuple | None = None):
        super().__init__(items)
        self.elem_type = elem_type
        self.custom_code = custom_code
        self.dict_header = dict_header

    def __repr__(self) -> str:
        return f"TypedArray({chr(self.elem_type) if self.elem_type else 0!r}, {list.__repr__(self)})"


class Dictionary(dict):
    def __init__(self, key_type: int = 0, value_type: int = 0, items=(), value_header: tuple | None = None):
        super().__init__(items)
        self.key_type = key_type
        self.value_type = value_type
        self.value_header = value_header


@dataclass(frozen=True)
class CustomData:
    code: int
    data: bytes


@dataclass(frozen=True)
class Raw:
    data: bytes


@dataclass
class OperationRequest:
    code: int
    params: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False, compare=False)


@dataclass
class OperationResponse:
    code: int
    return_code: int = 0
    debug_message: str | None = None
    params: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False, compare=False)


@dataclass
class EventData:
    code: int
    params: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False, compare=False)


@dataclass(frozen=True)
class CustomType:
    code: int
    pytype: type
    encode: Callable[[Any], bytes]
    decode: Callable[[bytes], Any]


class CustomTypeRegistry:
    def __init__(self):
        self.by_code: dict[int, CustomType] = {}
        self.by_type: dict[type, CustomType] = {}

    def register(self, code: int, pytype: type, encode: Callable[[Any], bytes],
                 decode: Callable[[bytes], Any]) -> None:
        ct = CustomType(code, pytype, encode, decode)
        self.by_code[code] = ct
        self.by_type[pytype] = ct

    def copy(self) -> "CustomTypeRegistry":
        r = CustomTypeRegistry()
        r.by_code = dict(self.by_code)
        r.by_type = dict(self.by_type)
        return r


class Reader:
    __slots__ = ("buf", "pos")

    def __init__(self, buf: bytes, pos: int = 0):
        self.buf = memoryview(buf) if not isinstance(buf, memoryview) else buf
        self.pos = pos

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.buf):
            raise ProtocolError(f"read past end ({n} bytes at {self.pos}/{len(self.buf)})")
        b = bytes(self.buf[self.pos:self.pos + n])
        self.pos += n
        return b

    def u8(self) -> int:
        if self.pos >= len(self.buf):
            raise ProtocolError("read past end")
        v = self.buf[self.pos]
        self.pos += 1
        return v

    def unpack(self, fmt: str):
        size = struct.calcsize(fmt)
        return struct.unpack(fmt, self.take(size))

    def remaining(self) -> int:
        return len(self.buf) - self.pos


class Protocol16:
    def __init__(self, registry: CustomTypeRegistry | None = None):
        if registry is None:
            from .customtypes import default_registry
            registry = default_registry()
        self.registry = registry

    def type_code_of(self, v: Any) -> int:
        if v is None:
            return T_NULL
        if isinstance(v, Raw):
            return v.data[0]
        if isinstance(v, bool):
            return T_BOOLEAN
        if isinstance(v, Byte):
            return T_BYTE
        if isinstance(v, Short):
            return T_SHORT
        if isinstance(v, Long):
            return T_LONG
        if isinstance(v, int):
            return T_INTEGER if -2**31 <= v < 2**31 else T_LONG
        if isinstance(v, Double):
            return T_DOUBLE
        if isinstance(v, float):
            return T_FLOAT
        if isinstance(v, str):
            return T_STRING
        if isinstance(v, (bytes, bytearray, memoryview)):
            return T_BYTE_ARRAY
        if isinstance(v, IntArray):
            return T_INT_ARRAY
        if isinstance(v, StringArray):
            return T_STRING_ARRAY
        if isinstance(v, TypedArray):
            return T_ARRAY
        if isinstance(v, (list, tuple)):
            return T_OBJECT_ARRAY
        if isinstance(v, Dictionary):
            return T_DICTIONARY
        if isinstance(v, dict):
            return T_HASHTABLE
        if isinstance(v, OperationRequest):
            return T_OP_REQUEST
        if isinstance(v, OperationResponse):
            return T_OP_RESPONSE
        if isinstance(v, EventData):
            return T_EVENT_DATA
        if isinstance(v, CustomData) or type(v) in self.registry.by_type:
            return T_CUSTOM
        raise ProtocolError(f"cannot serialize {type(v).__name__}")

    def encode(self, v: Any) -> bytes:
        out = bytearray()
        self.write(out, v, True)
        return bytes(out)

    def write(self, out: bytearray, v: Any, set_type: bool) -> None:
        if isinstance(v, Raw):
            if not set_type:
                raise ProtocolError("Raw value used where the type is implicit")
            out += v.data
            return
        t = self.type_code_of(v)
        if set_type:
            out.append(t)
        self.write_body(out, t, v)

    def write_body(self, out: bytearray, t: int, v: Any) -> None:
        if t == T_NULL:
            return
        if t == T_BOOLEAN:
            out.append(1 if v else 0)
        elif t == T_BYTE:
            out.append(int(v) & 0xFF)
        elif t == T_SHORT:
            out += struct.pack(">h", int(v))
        elif t == T_INTEGER:
            out += struct.pack(">i", int(v))
        elif t == T_LONG:
            out += struct.pack(">q", int(v))
        elif t == T_FLOAT:
            out += struct.pack(">f", float(v))
        elif t == T_DOUBLE:
            out += struct.pack(">d", float(v))
        elif t == T_STRING:
            self._write_string(out, v)
        elif t == T_BYTE_ARRAY:
            b = bytes(v)
            out += struct.pack(">i", len(b)) + b
        elif t == T_INT_ARRAY:
            out += struct.pack(">i", len(v))
            out += struct.pack(f">{len(v)}i", *[int(x) for x in v])
        elif t == T_STRING_ARRAY:
            self._write_count(out, len(v))
            for s in v:
                self._write_string(out, s)
        elif t == T_OBJECT_ARRAY:
            self._write_count(out, len(v))
            for x in v:
                self.write(out, x, True)
        elif t == T_ARRAY:
            self._write_typed_array(out, v)
        elif t == T_HASHTABLE:
            self._write_count(out, len(v))
            for k, x in v.items():
                self.write(out, k, True)
                self.write(out, x, True)
        elif t == T_DICTIONARY:
            self._write_dict_header(out, v.key_type, v.value_type, v.value_header)
            self._write_dict_elements(out, v, v.key_type, v.value_type)
        elif t == T_CUSTOM:
            code, data = self._custom_bytes(v)
            out.append(code)
            self._write_count(out, len(data))
            out += data
        elif t == T_OP_REQUEST:
            self.write_operation_request(out, v)
        elif t == T_OP_RESPONSE:
            self.write_operation_response(out, v)
        elif t == T_EVENT_DATA:
            self.write_event(out, v)
        else:
            raise ProtocolError(f"unsupported type code {t}")

    def _write_count(self, out: bytearray, n: int) -> None:
        if n > 32767:
            raise ProtocolError(f"collection too large for Protocol16: {n}")
        out += struct.pack(">h", n)

    def _write_string(self, out: bytearray, s: str) -> None:
        b = s.encode("utf-8")
        if len(b) > 32767:
            raise ProtocolError("string too long for Protocol16")
        out += struct.pack(">h", len(b)) + b

    def _custom_bytes(self, v: Any) -> tuple[int, bytes]:
        if isinstance(v, CustomData):
            return v.code, v.data
        ct = self.registry.by_type[type(v)]
        return ct.code, ct.encode(v)

    def _write_typed_array(self, out: bytearray, v: TypedArray) -> None:
        self._write_count(out, len(v))
        et = v.elem_type
        out.append(et)
        if et == T_CUSTOM:
            code = v.custom_code
            if code is None:
                raise ProtocolError("custom TypedArray without custom_code")
            out.append(code)
            for x in v:
                c, data = self._custom_bytes(x)
                self._write_count(out, len(data))
                out += data
        elif et == T_DICTIONARY:
            kt, vt, nested = (tuple(v.dict_header) + (None,))[:3] if v.dict_header else (0, 0, None)
            self._write_dict_header(out, kt, vt, nested)
            for x in v:
                self._write_dict_elements(out, x, kt, vt)
        else:
            for x in v:
                self.write_body(out, et, x)

    def _write_dict_header(self, out: bytearray, kt: int, vt: int, nested: tuple | None) -> None:
        out.append(kt)
        out.append(vt)
        if vt == T_DICTIONARY:
            nkt, nvt, nn = (tuple(nested) + (None,))[:3] if nested else (0, 0, None)
            self._write_dict_header(out, nkt, nvt, nn)

    def _write_dict_elements(self, out: bytearray, d: dict, kt: int, vt: int) -> None:
        self._write_count(out, len(d))
        for k, x in d.items():
            self._write_dict_value(out, k, kt)
            self._write_dict_value(out, x, vt)

    def _write_dict_value(self, out: bytearray, v: Any, t: int) -> None:
        if t in (T_UNKNOWN, T_NULL):
            self.write(out, v, True)
        elif t == T_DICTIONARY:
            if not isinstance(v, Dictionary):
                v = Dictionary(0, 0, v)
            self._write_dict_header(out, v.key_type, v.value_type, v.value_header)
            self._write_dict_elements(out, v, v.key_type, v.value_type)
        else:
            self.write_body(out, t, v)

    def write_parameter_table(self, out: bytearray, params: dict) -> None:
        self._write_count(out, len(params))
        for k, v in params.items():
            out.append(int(k) & 0xFF)
            self.write(out, v, True)

    def write_operation_request(self, out: bytearray, req: OperationRequest) -> None:
        out.append(req.code & 0xFF)
        self.write_parameter_table(out, req.params)

    def write_operation_response(self, out: bytearray, resp: OperationResponse) -> None:
        out.append(resp.code & 0xFF)
        out += struct.pack(">h", resp.return_code)
        self.write(out, resp.debug_message, True)
        self.write_parameter_table(out, resp.params)

    def write_event(self, out: bytearray, ev: EventData) -> None:
        out.append(ev.code & 0xFF)
        self.write_parameter_table(out, ev.params)

    def decode(self, data: bytes) -> Any:
        r = Reader(data)
        v = self.read(r, r.u8())
        return v

    def read(self, r: Reader, t: int) -> Any:
        if t in (T_NULL, T_UNKNOWN):
            return None
        if t == T_BOOLEAN:
            return r.u8() != 0
        if t == T_BYTE:
            return Byte(r.u8())
        if t == T_SHORT:
            return Short(r.unpack(">h")[0])
        if t == T_INTEGER:
            return r.unpack(">i")[0]
        if t == T_LONG:
            return Long(r.unpack(">q")[0])
        if t == T_FLOAT:
            return r.unpack(">f")[0]
        if t == T_DOUBLE:
            return Double(r.unpack(">d")[0])
        if t == T_STRING:
            return self._read_string(r)
        if t == T_BYTE_ARRAY:
            n = r.unpack(">i")[0]
            return r.take(n)
        if t == T_INT_ARRAY:
            n = r.unpack(">i")[0]
            if n < 0 or n * 4 > r.remaining():
                raise ProtocolError("bad int[] length")
            return IntArray(r.unpack(f">{n}i"))
        if t == T_STRING_ARRAY:
            n = self._read_count(r)
            return StringArray(self._read_string(r) for _ in range(n))
        if t == T_OBJECT_ARRAY:
            n = self._read_count(r)
            return [self.read(r, r.u8()) for _ in range(n)]
        if t == T_ARRAY:
            return self._read_typed_array(r)
        if t == T_HASHTABLE:
            n = self._read_count(r)
            d = {}
            for _ in range(n):
                k = self.read(r, r.u8())
                d[_hashable(k)] = self.read(r, r.u8())
            return d
        if t == T_DICTIONARY:
            kt, vt, nested = self._read_dict_header(r)
            return self._read_dict_elements(r, kt, vt, nested)
        if t == T_CUSTOM:
            code = r.u8()
            return self._read_custom_body(r, code)
        if t == T_OP_REQUEST:
            return self.read_operation_request(r)
        if t == T_OP_RESPONSE:
            return self.read_operation_response(r)
        if t == T_EVENT_DATA:
            return self.read_event(r)
        raise ProtocolError(f"unknown type code {t} at {r.pos - 1}")

    def _read_count(self, r: Reader) -> int:
        n = r.unpack(">h")[0]
        if n < 0:
            raise ProtocolError("negative count")
        return n

    def _read_string(self, r: Reader) -> str:
        n = r.unpack(">H")[0]
        return r.take(n).decode("utf-8", errors="surrogateescape")

    def _read_custom_body(self, r: Reader, code: int) -> Any:
        n = self._read_count(r)
        data = r.take(n)
        ct = self.registry.by_code.get(code)
        if ct is None:
            return CustomData(code, data)
        try:
            return ct.decode(data)
        except Exception as e:
            raise ProtocolError(f"custom type {code}: {e}") from e

    def _read_typed_array(self, r: Reader) -> TypedArray:
        n = self._read_count(r)
        et = r.u8()
        if et == T_ARRAY:
            return TypedArray(T_ARRAY, [self._read_typed_array(r) for _ in range(n)])
        if et == T_CUSTOM:
            code = r.u8()
            return TypedArray(T_CUSTOM, [self._read_custom_body(r, code) for _ in range(n)], custom_code=code)
        if et == T_DICTIONARY:
            kt, vt, nested = self._read_dict_header(r)
            items = [self._read_dict_elements(r, kt, vt, nested) for _ in range(n)]
            return TypedArray(T_DICTIONARY, items, dict_header=(kt, vt, nested))
        return TypedArray(et, [self.read(r, et) for _ in range(n)])

    def _read_dict_header(self, r: Reader) -> tuple:
        kt = r.u8()
        vt = r.u8()
        nested = self._read_dict_header(r) if vt == T_DICTIONARY else None
        return kt, vt, nested

    def _read_dict_elements(self, r: Reader, kt: int, vt: int, nested: tuple | None) -> Dictionary:
        n = self._read_count(r)
        d = Dictionary(kt, vt, value_header=nested)
        for _ in range(n):
            k = self._read_dict_value(r, kt, None)
            d[_hashable(k)] = self._read_dict_value(r, vt, nested)
        return d

    def _read_dict_value(self, r: Reader, t: int, nested: tuple | None) -> Any:
        if t in (T_UNKNOWN, T_NULL):
            return self.read(r, r.u8())
        if t == T_DICTIONARY:
            kt, vt, nn = self._read_dict_header(r)
            return self._read_dict_elements(r, kt, vt, nn)
        return self.read(r, t)

    def read_parameter_table(self, r: Reader) -> tuple[dict, dict]:
        n = self._read_count(r)
        params, raw = {}, {}
        for _ in range(n):
            k = r.u8()
            start = r.pos
            params[k] = self.read(r, r.u8())
            raw[k] = bytes(r.buf[start:r.pos])
        return params, raw

    def read_operation_request(self, r: Reader) -> OperationRequest:
        code = r.u8()
        params, raw = self.read_parameter_table(r)
        return OperationRequest(code, params, raw)

    def read_operation_response(self, r: Reader) -> OperationResponse:
        code = r.u8()
        rc = r.unpack(">h")[0]
        dbg = self.read(r, r.u8())
        params, raw = self.read_parameter_table(r)
        return OperationResponse(code, rc, dbg, params, raw)

    def read_event(self, r: Reader) -> EventData:
        code = r.u8()
        params, raw = self.read_parameter_table(r)
        return EventData(code, params, raw)


def _hashable(k: Any) -> Any:
    if isinstance(k, (list, dict)):
        return tuple(k) if isinstance(k, list) else tuple(sorted(k.items()))
    return k
