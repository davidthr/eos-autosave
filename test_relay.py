import unittest
from unittest.mock import patch
import relay


class LinuxInterface(unittest.TestCase):
    @patch.object(relay.sys, "platform", "linux")
    @patch.object(relay.subprocess, "check_output")
    def test_private_network(self, output):
        output.return_value = b'[{"addr_info":[{"local":"192.168.1.45","prefixlen":24}]}]'
        host, network = relay.interface()
        self.assertEqual(host, "192.168.1.45")
        self.assertEqual(str(network), "192.168.1.0/24")
