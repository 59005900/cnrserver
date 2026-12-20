from __future__ import annotations

import logging
import uuid

from .codes import Err, GameProp, JoinMode, Op, P
from .lobby import lobby_key
from .peer import Application, ServerPeer
from .protocol16 import Byte, OperationRequest, OperationResponse, StringArray, TypedArray, T_BOOLEAN

log = logging.getLogger("photon.master")


class MasterApp(Application):
    role = "master"

    def __init__(self, world):
        self.world = world
        self.handlers = {
            Op.AUTHENTICATE: self.authenticate,
            Op.AUTHENTICATE_ONCE: self.authenticate,
            Op.JOIN_LOBBY: self.join_lobby,
            Op.LEAVE_LOBBY: self.leave_lobby,
            Op.CREATE_GAME: self.create_game,
            Op.JOIN_GAME: self.join_game,
            Op.JOIN_RANDOM_GAME: self.join_random,
            Op.FIND_FRIENDS: self.find_friends,
            Op.GET_LOBBY_STATS: self.lobby_stats,
            Op.SERVER_SETTINGS: self.ok,
        }

    def on_operation(self, peer: ServerPeer, req: OperationRequest, reliable: bool, channel: int) -> None:
        h = self.handlers.get(req.code)
        if h is None:
            peer.send_response(OperationResponse(req.code, Err.INVALID_OPERATION, "not supported on master"))
            return
        if req.code not in (Op.AUTHENTICATE, Op.AUTHENTICATE_ONCE) and not peer.authenticated:
            peer.send_response(OperationResponse(req.code, Err.OPERATION_NOT_ALLOWED_IN_CURRENT_STATE,
                                                 "authenticate first"))
            return
        h(peer, req)

    def on_disconnect(self, peer: ServerPeer) -> None:
        self.world.lobbies.leave(peer)
        self.world.master_peers.discard(peer)

    def ok(self, peer, req):
        peer.send_response(OperationResponse(req.code))

    def authenticate(self, peer: ServerPeer, req: OperationRequest) -> None:
        p = req.params
        if not self.world.app_allowed(p.get(P.APPLICATION_ID), p.get(P.APP_VERSION)):
            peer.send_response(OperationResponse(req.code, Err.INVALID_AUTHENTICATION, "unknown app/version"))
            return
        user = p.get(P.USER_ID) or self.world.user_for_token(p.get(P.SECRET))
        params = {}
        if not user:
            user = self.world.new_user_id()
            params[P.USER_ID] = user
        peer.user_id = user
        peer.authenticated = True
        peer.data["app_version"] = p.get(P.APP_VERSION)
        params[P.SECRET] = self.world.issue_token(user)
        self.world.master_peers.add(peer)
        peer.send_response(OperationResponse(req.code, 0, None, params))

    def join_lobby(self, peer: ServerPeer, req: OperationRequest) -> None:
        peer.send_response(OperationResponse(req.code))
        self.world.lobbies.join(peer, lobby_key(req.params), list(self.world.rooms.values()))

    def leave_lobby(self, peer: ServerPeer, req: OperationRequest) -> None:
        self.world.lobbies.leave(peer)
        peer.send_response(OperationResponse(req.code))

    def _to_gameserver(self, peer: ServerPeer, req: OperationRequest, name: str) -> None:
        peer.send_response(OperationResponse(req.code, 0, None, {
            P.ROOM_NAME: name, P.ADDRESS: self.world.address("gameserver", peer.transport)}))

    def create_game(self, peer: ServerPeer, req: OperationRequest) -> None:
        name = req.params.get(P.ROOM_NAME) or str(uuid.uuid4())
        if name in self.world.rooms:
            peer.send_response(OperationResponse(req.code, Err.GAME_ID_ALREADY_EXISTS, "game id already exists"))
            return
        self._to_gameserver(peer, req, name)

    def join_game(self, peer: ServerPeer, req: OperationRequest) -> None:
        name = req.params.get(P.ROOM_NAME)
        mode = int(req.params.get(P.JOIN_MODE) or 0)
        room = self.world.rooms.get(name) if name else None
        if room is None:
            if mode == JoinMode.CREATE_IF_NOT_EXISTS and name:
                self._to_gameserver(peer, req, name)
            else:
                peer.send_response(OperationResponse(req.code, Err.GAME_DOES_NOT_EXIST, "game does not exist"))
            return
        if not room.is_open:
            peer.send_response(OperationResponse(req.code, Err.GAME_CLOSED, "game closed"))
        elif room.is_full():
            peer.send_response(OperationResponse(req.code, Err.GAME_FULL, "game full"))
        else:
            self._to_gameserver(peer, req, name)

    def join_random(self, peer: ServerPeer, req: OperationRequest) -> None:
        p = req.params
        expected = dict(p.get(P.GAME_PROPERTIES) or {})
        max_players = int(expected.pop(GameProp.MAX_PLAYERS, 0) or 0)
        room = self.world.lobbies.match_random(list(self.world.rooms.values()), lobby_key(p), expected,
                                               max_players, int(p.get(P.MATCHMAKING_TYPE) or 0))
        if room is None:
            peer.send_response(OperationResponse(req.code, Err.NO_RANDOM_MATCH_FOUND, "no match found"))
        else:
            self._to_gameserver(peer, req, room.name)

    def find_friends(self, peer: ServerPeer, req: OperationRequest) -> None:
        users = list(req.params.get(P.FIND_FRIENDS_REQUEST_LIST) or [])
        found = [self.world.find_user(u) for u in users]
        peer.send_response(OperationResponse(req.code, 0, None, {
            P.FIND_FRIENDS_RESPONSE_ONLINE_LIST: TypedArray(T_BOOLEAN, [f[0] for f in found]),
            P.FIND_FRIENDS_RESPONSE_ROOM_ID_LIST: StringArray([f[1] for f in found])}))

    def lobby_stats(self, peer: ServerPeer, req: OperationRequest) -> None:
        keys = sorted({r.lobby for r in self.world.rooms.values()} | set(self.world.lobbies.members))
        from .protocol16 import IntArray
        peers = [sum(r.player_count for r in self.world.rooms.values() if r.lobby == k)
                 + len(self.world.lobbies.members.get(k, ())) for k in keys]
        games = [sum(1 for r in self.world.rooms.values() if r.lobby == k) for k in keys]
        peer.send_response(OperationResponse(req.code, 0, None, {
            P.LOBBY_NAME: StringArray([k[0] for k in keys]),
            P.LOBBY_TYPE: bytes(Byte(k[1]) for k in keys),
            P.PEER_COUNT: IntArray(peers), P.GAME_COUNT: IntArray(games)}))
