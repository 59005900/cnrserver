from __future__ import annotations

import asyncio
import logging

from .codes import Err, Ev, GameProp, JoinMode, Op, P
from .lobby import lobby_key
from .peer import Application, ServerPeer
from .protocol16 import Byte, EventData, OperationRequest, OperationResponse, StringArray
from .rooms import Room

log = logging.getLogger("photon.gameserver")


class GameServerApp(Application):
    role = "gameserver"

    def __init__(self, world):
        self.world = world
        self.cfg = world.config
        self.handlers = {
            Op.AUTHENTICATE: self.authenticate,
            Op.AUTHENTICATE_ONCE: self.authenticate,
            Op.CREATE_GAME: self.create_game,
            Op.JOIN_GAME: self.join_game,
            Op.LEAVE: self.leave,
            Op.RAISE_EVENT: self.raise_event,
            Op.SET_PROPERTIES: self.set_properties,
            Op.GET_PROPERTIES: self.get_properties,
            Op.CHANGE_GROUPS: self.change_groups,
        }

    def on_operation(self, peer: ServerPeer, req: OperationRequest, reliable: bool, channel: int) -> None:
        h = self.handlers.get(req.code)
        if h is None:
            peer.send_response(OperationResponse(req.code, Err.INVALID_OPERATION, "not supported on game server"))
            return
        if req.code in (Op.LEAVE, Op.RAISE_EVENT, Op.SET_PROPERTIES, Op.GET_PROPERTIES, Op.CHANGE_GROUPS):
            if "room" not in peer.data:
                peer.send_response(OperationResponse(req.code, Err.OPERATION_NOT_ALLOWED_IN_CURRENT_STATE,
                                                     "not in a room"))
                return
        h(peer, req, reliable, channel)

    def on_disconnect(self, peer: ServerPeer) -> None:
        self._leave_room(peer)

    def authenticate(self, peer, req, reliable, channel):
        p = req.params
        user = self.world.user_for_token(p.get(P.SECRET))
        if user is None and self.cfg.get_path("auth.require_token_on_gameserver"):
            peer.send_response(OperationResponse(req.code, Err.INVALID_AUTHENTICATION, "bad token"))
            return
        peer.user_id = user or p.get(P.USER_ID) or self.world.new_user_id()
        peer.authenticated = True
        peer.send_response(OperationResponse(req.code))

    def _new_room(self, name: str, p: dict) -> Room:
        props = dict(p.get(P.GAME_PROPERTIES) or {})
        limit = self.cfg.get_path("rooms.max_players_limit", 255)
        if int(props.get(GameProp.MAX_PLAYERS) or 0) > limit:
            props[Byte(GameProp.MAX_PLAYERS)] = Byte(limit)
        listed = props.get(GameProp.PROPS_LISTED_IN_LOBBY)
        if isinstance(listed, list) and not isinstance(listed, StringArray):
            props[Byte(GameProp.PROPS_LISTED_IN_LOBBY)] = StringArray(listed)
        ttl = min(int(p.get(P.EMPTY_ROOM_TTL) or 0), self.cfg.get_path("rooms.max_empty_room_ttl_ms", 300000))
        cleanup = p.get(P.CLEANUP_CACHE_ON_LEAVE)
        room = Room(name, lobby_key(p), props,
                    cleanup_cache_on_leave=True if cleanup is None else bool(cleanup),
                    suppress_room_events=bool(p.get(P.SUPPRESS_ROOM_EVENTS)),
                    publish_user_id=bool(p.get(P.PUBLISH_USER_ID)),
                    player_ttl=int(p.get(P.PLAYER_TTL) or 0), empty_room_ttl=ttl,
                    plugin_names=list(p.get(P.PLUGINS) or []))
        return room

    def create_game(self, peer, req, reliable, channel):
        name = req.params.get(P.ROOM_NAME)
        if not name:
            peer.send_response(OperationResponse(req.code, Err.INVALID_OPERATION, "room name required"))
            return
        if name in self.world.rooms:
            peer.send_response(OperationResponse(req.code, Err.GAME_ID_ALREADY_EXISTS, "game id already exists"))
            return
        self._enter(peer, req, self._new_room(name, req.params), created=True)

    def join_game(self, peer, req, reliable, channel):
        p = req.params
        name = p.get(P.ROOM_NAME)
        room = self.world.rooms.get(name)
        if room is None:
            if int(p.get(P.JOIN_MODE) or 0) == JoinMode.CREATE_IF_NOT_EXISTS and name:
                self._enter(peer, req, self._new_room(name, p), created=True)
            else:
                peer.send_response(OperationResponse(req.code, Err.GAME_DOES_NOT_EXIST, "game does not exist"))
            return
        if not room.is_open:
            peer.send_response(OperationResponse(req.code, Err.GAME_CLOSED, "game closed"))
        elif room.is_full():
            peer.send_response(OperationResponse(req.code, Err.GAME_FULL, "game full"))
        else:
            self._enter(peer, req, room, created=False)

    def _enter(self, peer: ServerPeer, req: OperationRequest, room: Room, created: bool) -> None:
        if "room" in peer.data:
            peer.send_response(OperationResponse(req.code, Err.OPERATION_NOT_ALLOWED_IN_CURRENT_STATE,
                                                 "already in a room"))
            return
        if created:
            room.plugin = self.world.plugins.create(room.plugin_names, room, self.world)
            if room.plugin is None:
                peer.send_response(OperationResponse(req.code, Err.PLUGIN_MISMATCH, "unknown plugin"))
                return
        actor = room.add_actor(peer, dict(req.params.get(P.PLAYER_PROPERTIES) or {}), peer.user_id or "")
        hook = room.plugin.on_create if created else room.plugin.on_join
        err = hook(actor, req.params)
        if err:
            room.remove_actor(actor.nr)
            peer.send_response(OperationResponse(req.code, int(err), "refused by plugin"))
            return
        if created:
            self.world.rooms[room.name] = room
        peer.data["room"] = room
        peer.data["actor"] = actor
        params = {P.ACTOR_NR: actor.nr, P.GAME_PROPERTIES: room.props,
                  P.PLAYER_PROPERTIES: room.actor_props_table(exclude=actor.nr),
                  P.ACTOR_LIST: room.actor_list()}
        if created and room.plugin_names and self.cfg.get_path("rooms.send_create_plugin_info"):
            params[P.PLUGIN_NAME] = room.plugin.name
            params[P.PLUGIN_VERSION] = room.plugin.version
        peer.send_response(OperationResponse(req.code, 0, None, params))
        if not room.suppress_room_events:
            room.send(room.actors.values(), room.join_event(actor))
        for ev in room.cached_events_for_join():
            peer.send_event(ev)
        room.plugin.after_join(actor)
        log.info("%s joined %r as actor %s (%s)", peer, room.name, actor.nr, "created" if created else "joined")
        self.world.room_changed(room)

    def leave(self, peer, req, reliable, channel):
        peer.send_response(OperationResponse(req.code))
        self._leave_room(peer, inactive=bool(req.params.get(P.IS_INACTIVE)))

    def _leave_room(self, peer: ServerPeer, inactive: bool = False) -> None:
        room: Room | None = peer.data.pop("room", None)
        actor = peer.data.pop("actor", None)
        if room is None or actor is None:
            return
        new_master = room.remove_actor(actor.nr)
        room.plugin.on_leave(actor)
        if not room.suppress_room_events and room.actors:
            room.send(room.actors.values(), room.leave_event(actor.nr, new_master, inactive))
        log.info("%s left %r (actor %s)", peer, room.name, actor.nr)
        if room.actors:
            self.world.room_changed(room)
        elif room.empty_room_ttl > 0:
            try:
                loop = asyncio.get_running_loop()
                room.expiry_handle = loop.call_later(room.empty_room_ttl / 1000, self._expire, room)
            except RuntimeError:
                self.world.remove_room(room)
            self.world.room_changed(room)
        else:
            self.world.remove_room(room)

    def _expire(self, room: Room) -> None:
        room.expiry_handle = None
        if not room.actors:
            self.world.remove_room(room)

    def raise_event(self, peer, req, reliable, channel):
        room: Room = peer.data["room"]
        actor = peer.data["actor"]
        p = req.params
        code = int(p.get(P.CODE, 0))
        data, raw = p.get(P.DATA), req.raw.get(P.DATA)
        option = int(p.get(P.CACHE) or 0)
        targets = p.get(P.ACTOR_LIST)
        if self.cfg.get_path("operations.respond_to_raise_event"):
            peer.send_response(OperationResponse(req.code), channel)
        if not room.plugin.on_raise_event(actor, code, data, p):
            return
        if not room.apply_caching(option, code, actor.nr, data, raw, targets, self.world.codec):
            return
        receivers = room.select_receivers(actor.nr, int(p.get(P.RECEIVER_GROUP) or 0), targets,
                                          int(p.get(P.GROUP) or 0))
        room.send(receivers, room.make_event(code, actor.nr, raw, data), reliable, channel)

    def set_properties(self, peer, req, reliable, channel):
        room: Room = peer.data["room"]
        actor = peer.data["actor"]
        p = req.params
        props = p.get(P.PROPERTIES)
        if not isinstance(props, dict):
            peer.send_response(OperationResponse(req.code, Err.INVALID_OPERATION, "properties missing"))
            return
        target = int(p.get(P.ACTOR_NR) or 0)
        expected = p.get(P.EXPECTED_VALUES)
        if not room.plugin.on_set_properties(actor, target, props):
            peer.send_response(OperationResponse(req.code, Err.PLUGIN_REPORTED_ERROR, "refused by plugin"))
            return
        if target > 0:
            ok, applied = room.set_actor_props(target, props, expected)
        else:
            ok, applied = room.set_room_props(props, expected)
        if not ok:
            peer.send_response(OperationResponse(req.code, Err.INVALID_OPERATION, "expected values mismatch"))
            return
        peer.send_response(OperationResponse(req.code))
        if p.get(P.BROADCAST) and applied:
            ev = EventData(Ev.PROPERTIES_CHANGED, {P.TARGET_ACTOR_NR: target, P.PROPERTIES: applied,
                                                   P.ACTOR_NR: actor.nr})
            recv = room.actors.values() if expected else [a for a in room.actors.values() if a.nr != actor.nr]
            room.send(recv, ev)
        if target == 0:
            self.world.room_changed(room)

    def get_properties(self, peer, req, reliable, channel):
        room: Room = peer.data["room"]
        peer.send_response(OperationResponse(req.code, 0, None, {
            P.GAME_PROPERTIES: room.props, P.PLAYER_PROPERTIES: room.actor_props_table()}))

    def change_groups(self, peer, req, reliable, channel):
        actor = peer.data["actor"]
        remove, add = req.params.get(P.REMOVE), req.params.get(P.ADD)
        if remove is not None:
            if len(remove) == 0:
                actor.groups.clear()
                actor.all_groups = False
            else:
                actor.groups.difference_update(remove)
        if add is not None:
            if len(add) == 0:
                actor.all_groups = True
            else:
                actor.groups.update(add)
        if self.cfg.get_path("operations.respond_to_change_groups"):
            peer.send_response(OperationResponse(req.code))
