from __future__ import annotations

import struct

_FMT = {
    "int8": "<b", "uint8": "<B", "int16": "<h", "uint16": "<H",
    "int32": "<i", "uint32": "<I", "int64": "<q", "uint64": "<Q",
    "float": "<f", "double": "<d",
}
_STRUCTS = {name: struct.Struct(fmt) for name, fmt in _FMT.items()}


class StreamError(ValueError):
    pass


class Writer:
    __slots__ = ("_buf",)

    def __init__(self) -> None:
        self._buf = bytearray()

    def __len__(self) -> int:
        return len(self._buf)

    def getvalue(self) -> bytes:
        return bytes(self._buf)

    def write_raw(self, data: bytes | bytearray | memoryview) -> "Writer":
        self._buf += data
        return self

    def write(self, kind: str, value) -> "Writer":
        try:
            self._buf += _STRUCTS[kind].pack(value)
        except struct.error as exc:
            raise StreamError(f"cannot write {value!r} as {kind}: {exc}") from None
        return self

    def int8(self, v: int) -> "Writer": return self.write("int8", v)
    def uint8(self, v: int) -> "Writer": return self.write("uint8", v)
    def int16(self, v: int) -> "Writer": return self.write("int16", v)
    def uint16(self, v: int) -> "Writer": return self.write("uint16", v)
    def int32(self, v: int) -> "Writer": return self.write("int32", v)
    def uint32(self, v: int) -> "Writer": return self.write("uint32", v)
    def int64(self, v: int) -> "Writer": return self.write("int64", v)
    def uint64(self, v: int) -> "Writer": return self.write("uint64", v)
    def float(self, v: float) -> "Writer": return self.write("float", v)
    def double(self, v: float) -> "Writer": return self.write("double", v)

    def string(self, v: str | bytes) -> "Writer":
        data = v if isinstance(v, (bytes, bytearray)) else v.encode("ascii", "replace")
        if b"\x00" in data:
            raise StreamError("KBE STRING cannot contain NUL")
        self._buf += data
        self._buf.append(0)
        return self

    def blob(self, v: bytes | bytearray | memoryview) -> "Writer":
        data = bytes(v)
        self.uint32(len(data))
        self._buf += data
        return self


class Reader:
    __slots__ = ("_data", "pos")

    def __init__(self, data: bytes | bytearray | memoryview, pos: int = 0) -> None:
        self._data = bytes(data)
        self.pos = pos

    def remaining(self) -> int:
        return len(self._data) - self.pos

    def eof(self) -> bool:
        return self.pos >= len(self._data)

    def rest(self) -> bytes:
        out = self._data[self.pos:]
        self.pos = len(self._data)
        return out

    def raw(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self._data):
            raise StreamError(f"read of {n} bytes past end (pos={self.pos}, len={len(self._data)})")
        out = self._data[self.pos:self.pos + n]
        self.pos += n
        return out

    def read(self, kind: str):
        st = _STRUCTS[kind]
        if self.pos + st.size > len(self._data):
            raise StreamError(f"read {kind} past end (pos={self.pos}, len={len(self._data)})")
        (value,) = st.unpack_from(self._data, self.pos)
        self.pos += st.size
        return value

    def int8(self) -> int: return self.read("int8")
    def uint8(self) -> int: return self.read("uint8")
    def int16(self) -> int: return self.read("int16")
    def uint16(self) -> int: return self.read("uint16")
    def int32(self) -> int: return self.read("int32")
    def uint32(self) -> int: return self.read("uint32")
    def int64(self) -> int: return self.read("int64")
    def uint64(self) -> int: return self.read("uint64")
    def float(self) -> float: return self.read("float")
    def double(self) -> float: return self.read("double")

    def string(self) -> str:
        end = self._data.find(b"\x00", self.pos)
        if end < 0:
            raise StreamError("unterminated KBE STRING")
        out = self._data[self.pos:end].decode("ascii", "replace")
        self.pos = end + 1
        return out

    def blob(self) -> bytes:
        return self.raw(self.uint32())
