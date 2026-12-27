from __future__ import annotations

from typing import Any, Callable

from .entitydef import EntityTypeDef

Sender = Callable[[str, bytes], None]


class _ClientCaller:
    __slots__ = ("_entity",)

    def __init__(self, entity: "Entity") -> None:
        self._entity = entity

    def __getattr__(self, method: str) -> Callable[..., None]:
        if method not in self._entity.typedef.client_by_name:
            raise AttributeError(f"{self._entity.type_name} has no client method {method!r}")
        return lambda *args: self._entity.call_client(method, *args)


class Entity:
    def __init__(self, entity_id: int, typedef: EntityTypeDef, account: str, rnd_uuid: int,
                 sender: Sender | None = None) -> None:
        self.id = entity_id
        self.typedef = typedef
        self.account = account
        self.rnd_uuid = rnd_uuid
        self.sender = sender
        self.props: dict[str, Any] = {p.name: p.type.default() for p in typedef.properties}
        self.pre_proxy_properties: tuple[str, ...] = ()
        self.data: dict[str, Any] = {}
        self.client = _ClientCaller(self)

    @property
    def type_name(self) -> str:
        return self.typedef.name

    @property
    def online(self) -> bool:
        return self.sender is not None

    def call_client(self, method: str, *args: Any) -> None:
        body = self.typedef.encode_client_call(self.id, method, args)
        self._send("Client_onRemoteMethodCall", body)

    def set(self, **values: Any) -> None:
        for name in values:
            if name not in self.typedef.props_by_name:
                raise KeyError(f"{self.type_name} has no property {name!r}")
        self.props.update(values)
        if self.online:
            self._send("Client_onUpdatePropertys", self.typedef.encode_property_update(self.id, values))

    def initial_property_updates(self, all_before: bool) -> tuple[bytes | None, bytes | None]:
        remaining = dict(self.props)
        names = tuple(remaining) if all_before else self.pre_proxy_properties
        early = {name: remaining.pop(name) for name in names}
        encode = self.typedef.encode_property_update
        return (encode(self.id, early) if early else None,
                encode(self.id, remaining) if remaining else None)

    def _send(self, name: str, body: bytes) -> None:
        if self.sender is None:
            raise RuntimeError(f"{self.type_name}({self.id}) has no client connection")
        self.sender(name, body)
