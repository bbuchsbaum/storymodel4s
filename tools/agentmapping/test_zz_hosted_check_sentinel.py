"""Deliberately failing test, present for one commit only.

It proves that the hosted Python tools check fails when a test under tools/agentmapping
fails. The next commit removes it.
"""

import unittest


class HostedCheckSentinel(unittest.TestCase):
    def test_the_hosted_check_fails_when_a_tool_test_fails(self):
        self.fail("deliberate failure: the hosted check must report this")


if __name__ == "__main__":
    unittest.main()
