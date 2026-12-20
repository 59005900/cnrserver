import unittest

from _store_fixture import last, setup

from cnrserver.game import profile
from cnrserver.proto import message


class CustomActions(unittest.TestCase):
    def setUp(self):
        setup(self, profile)

    def test_each_follow_pays_once(self):
        for action in (4, 3):
            self.req("notifyCustomActionNew", action, 0, "")
            code, got, _, raw = last(self, "onCustomActionResultNew")
            rewards = message("riovox.protocol.common.client.RewardList").FromString(raw).rewards
            self.assertEqual((code, got, [(r.type, r.num) for r in rewards]), (200, action, [(1, 200)]))
        self.assertEqual(self.e.props["coins"], 10400)
        self.req("notifyCustomActionNew", 4, 0, "")
        self.assertEqual(last(self, "onCustomActionResultNew")[0], 201)
        self.assertEqual(self.e.props["coins"], 10400)

    def test_every_other_action_gets_a_reply(self):
        # The client waits on a loading screen until it hears back, so no action may go unanswered.
        for action in (1, 2, 5, 6, 7, 8, 11):
            self.e.client.reset_mock()
            self.req("notifyCustomActionNew", action, 0, "")
            self.assertEqual(last(self, "onCustomActionResultNew")[:2], (200 if action == 8 else 201, action))
