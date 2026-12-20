import asyncio
import socket
import unittest
from unittest import mock

import _path  # noqa: F401

from cnrserver.core import publichost
from cnrserver.core.publichost import PublicHost


def answer(ip):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]


class PublicHostTest(unittest.IsolatedAsyncioTestCase):
    def test_numeric_address_is_used_as_is(self):
        with mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("no lookup")):
            host = PublicHost("203.0.113.7")
        self.assertEqual((host.ip, host.dynamic, host.describe()), ("203.0.113.7", False, "203.0.113.7"))

    def test_unknown_name_stops_the_server(self):
        with mock.patch.object(socket, "getaddrinfo", side_effect=socket.gaierror("not found")):
            with self.assertRaisesRegex(ValueError, "could not be looked up"):
                PublicHost("cnr.example.invalid")

    async def test_name_follows_a_changed_address(self):
        with mock.patch.object(socket, "getaddrinfo", return_value=answer("203.0.113.7")):
            host = PublicHost("cnr.example.com")
        self.assertEqual(host.describe(), "cnr.example.com (203.0.113.7)")
        seen = []
        host.listeners.append(seen.append)
        loop = asyncio.get_running_loop()
        with mock.patch.object(loop, "getaddrinfo", mock.AsyncMock(return_value=answer("198.51.100.4"))):
            await host.refresh()
            await host.refresh()
        self.assertEqual((host.ip, seen), ("198.51.100.4", ["198.51.100.4"]))
        # A failed lookup keeps the last good address instead of advertising nothing.
        with mock.patch.object(loop, "getaddrinfo", mock.AsyncMock(side_effect=socket.gaierror("down"))):
            await host.refresh()
        self.assertEqual(host.ip, "198.51.100.4")

    def test_refresh_interval(self):
        self.assertEqual(publichost.REFRESH_SECONDS, 60)
