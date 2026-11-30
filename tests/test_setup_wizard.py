"""Unit tests for bin/setup-wizard. Run: python3 -B -m unittest discover -s tests"""
import base64
import importlib.machinery
import json
import importlib.util
import ipaddress
import os
import stat
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_loader = importlib.machinery.SourceFileLoader("setup_wizard", str(REPO / "bin" / "setup-wizard"))
_spec = importlib.util.spec_from_loader("setup_wizard", _loader)
wizard = importlib.util.module_from_spec(_spec)
_loader.exec_module(wizard)

IP_LINK = [
    {"ifname": "lo", "link_type": "loopback", "operstate": "UNKNOWN", "address": "00:00:00:00:00:00"},
    {"ifname": "wlp3s0", "link_type": "ether", "operstate": "UP", "address": "aa:aa:aa:aa:aa:01"},
    {"ifname": "enp2s0", "link_type": "ether", "operstate": "UP", "address": "aa:aa:aa:aa:aa:02"},
    {"ifname": "enx001", "link_type": "ether", "operstate": "DOWN", "address": "aa:aa:aa:aa:aa:03"},
    {"ifname": "docker0", "link_type": "ether", "operstate": "DOWN", "address": "aa:aa:aa:aa:aa:04"},
    {"ifname": "veth12ab", "link_type": "ether", "operstate": "UP", "address": "aa:aa:aa:aa:aa:05"},
]
IP_ADDR = [{"ifname": "enp2s0", "addr_info": [
    {"family": "inet6", "local": "fe80::1", "prefixlen": 64},
    {"family": "inet", "local": "192.168.1.57", "prefixlen": 24}]}]
IP_ROUTE = [{"dst": "default", "gateway": "192.168.1.1", "dev": "enp2s0"},
            {"dst": "192.168.1.0/24", "dev": "enp2s0"}]


class InterfaceTests(unittest.TestCase):
    def test_lists_physical_interfaces_ethernet_with_cable_first(self):
        interfaces = wizard.list_interfaces(IP_LINK, lambda name: name.startswith("wl"))
        self.assertEqual([i["name"] for i in interfaces], ["enp2s0", "enx001", "wlp3s0"])
        self.assertEqual(interfaces[2]["type"], "wifi")
        self.assertFalse(interfaces[1]["up"])

    def test_current_ipv4_reads_lease_and_gateway(self):
        address, gateway = wizard.current_ipv4(IP_ADDR, IP_ROUTE, "enp2s0")
        self.assertEqual(str(address), "192.168.1.57/24")
        self.assertEqual(gateway, "192.168.1.1")

    def test_current_ipv4_without_lease(self):
        self.assertEqual(wizard.current_ipv4(IP_ADDR, IP_ROUTE, "wlp3s0"), (None, None))


class SuggestAddressTests(unittest.TestCase):
    def test_suggests_200_in_a_slash_24(self):
        current = ipaddress.ip_interface("192.168.1.57/24")
        self.assertEqual(str(wizard.suggest_address(current, "192.168.1.1", lambda a: False)), "192.168.1.200/24")

    def test_skips_taken_addresses_and_the_current_lease(self):
        current = ipaddress.ip_interface("192.168.1.201/24")
        taken = {"192.168.1.200"}
        suggestion = wizard.suggest_address(current, "192.168.1.1", lambda a: str(a) in taken)
        self.assertEqual(str(suggestion), "192.168.1.202/24")

    def test_small_subnet_uses_the_middle(self):
        current = ipaddress.ip_interface("10.0.0.2/28")
        self.assertEqual(str(wizard.suggest_address(current, "10.0.0.1", lambda a: False)), "10.0.0.7/28")

    def test_returns_none_when_everything_is_taken(self):
        current = ipaddress.ip_interface("10.0.0.2/30")
        self.assertIsNone(wizard.suggest_address(current, "10.0.0.1", lambda a: True))

    def test_large_subnet_does_not_enumerate_hosts(self):
        current = ipaddress.ip_interface("10.1.2.3/8")
        self.assertEqual(str(wizard.suggest_address(current, "10.0.0.1", lambda a: False)), "10.0.0.200/8")


class ParseStaticTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(wizard.parse_static("192.168.1.200/24", "192.168.1.1", "1.1.1.1, 8.8.8.8"),
                         {"address": "192.168.1.200/24", "gateway": "192.168.1.1", "dns": ["1.1.1.1", "8.8.8.8"]})

    def test_rejects(self):
        cases = [("192.168.1.200", "192.168.1.1", "1.1.1.1"),       # no prefix
                 ("192.168.1.200/24", "10.0.0.1", "1.1.1.1"),       # gateway outside subnet
                 ("192.168.1.200/24", "192.168.1.200", "1.1.1.1"),  # gateway = own address
                 ("192.168.1.255/24", "192.168.1.1", "1.1.1.1"),    # broadcast
                 ("192.168.1.200/24", "192.168.1.1", "dns.google"),
                 ("192.168.1.200/24", "192.168.1.1", " "),
                 ("300.1.1.1/24", "192.168.1.1", "1.1.1.1")]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                wizard.parse_static(*case)


class RenderNetplanTests(unittest.TestCase):
    def test_static_ethernet(self):
        net = {"interface": "enp2s0", "mac": "aa:aa:aa:aa:aa:02", "type": "ethernet", "mode": "static",
               "address": "192.168.1.200/24", "gateway": "192.168.1.1", "dns": ["1.1.1.1"]}
        config = wizard.render_netplan(net)["network"]["ethernets"]["enp2s0"]
        self.assertEqual(config["match"], {"macaddress": "aa:aa:aa:aa:aa:02"})
        self.assertFalse(config["dhcp4"])
        self.assertEqual(config["routes"], [{"to": "default", "via": "192.168.1.1"}])

    def test_dhcp_wifi(self):
        net = {"interface": "wlp3s0", "mac": "aa:aa:aa:aa:aa:01", "type": "wifi", "mode": "dhcp", "wifi_ssid": "Home"}
        network = wizard.render_netplan(net, "secret-pass")["network"]
        self.assertNotIn("ethernets", network)
        self.assertEqual(network["wifis"]["wlp3s0"]["access-points"], {"Home": {"password": "secret-pass"}})
        self.assertTrue(network["wifis"]["wlp3s0"]["dhcp4"])


class SshWillDropTests(unittest.TestCase):
    STATIC = {"mode": "static", "address": "192.168.18.200/24"}

    def test_new_static_address_drops_the_session(self):
        self.assertTrue(wizard.ssh_will_drop(self.STATIC, {"192.168.18.57"}))

    def test_same_address_keeps_the_session(self):
        self.assertFalse(wizard.ssh_will_drop(self.STATIC, {"192.168.18.200"}))

    def test_no_ssh_session_means_console(self):
        self.assertFalse(wizard.ssh_will_drop(self.STATIC, set()))

    def test_dhcp_may_change_the_address(self):
        self.assertTrue(wizard.ssh_will_drop({"mode": "dhcp"}, {"192.168.18.57"}))


LSBLK = {"blockdevices": [
    {"name": "sda", "path": "/dev/sda", "size": "238G", "type": "disk", "fstype": None, "uuid": None, "mountpoints": [None],
     "children": [
         {"name": "sda1", "path": "/dev/sda1", "size": "1G", "type": "part", "fstype": "vfat", "uuid": "A1", "mountpoints": ["/boot/efi"]},
         {"name": "sda3", "path": "/dev/sda3", "size": "236G", "type": "part", "fstype": "LVM2_member", "uuid": "A3", "mountpoints": [None],
          "children": [{"name": "ubuntu--vg-ubuntu--lv", "path": "/dev/mapper/ubuntu--vg-ubuntu--lv", "size": "236G",
                        "type": "lvm", "fstype": "ext4", "uuid": "ROOT", "mountpoints": ["/"]}]}]},
    {"name": "sdb", "path": "/dev/sdb", "size": "931G", "type": "disk", "fstype": None, "uuid": None, "mountpoints": [None],
     "children": [{"name": "sdb1", "path": "/dev/sdb1", "size": "931G", "type": "part", "fstype": "ext4",
                   "uuid": "DATA", "label": "data", "mountpoints": [None]}]},
    {"name": "sdc", "path": "/dev/sdc", "size": "500G", "type": "disk", "fstype": None, "uuid": None, "mountpoints": [None]},
    {"name": "sdd", "path": "/dev/sdd", "size": "3G", "type": "disk", "fstype": "iso9660", "uuid": "USB", "mountpoints": [None]},
    {"name": "loop0", "path": "/dev/loop0", "size": "64M", "type": "loop", "fstype": "squashfs", "uuid": None, "mountpoints": ["/snap/core"]},
]}


class DataCandidateTests(unittest.TestCase):
    def test_skips_os_disk_installer_usb_and_loops(self):
        candidates = wizard.data_candidates(LSBLK)
        self.assertEqual([(c["path"], c["empty"]) for c in candidates], [("/dev/sdb1", False), ("/dev/sdc", True)])
        self.assertEqual(candidates[0]["uuid"], "DATA")


class SecretsTests(unittest.TestCase):
    def test_parses_keys_with_their_help_from_the_real_example(self):
        keys = dict(wizard.parse_secrets_example((REPO / "secrets.env.example").read_text()))
        # Only what the secrets screen asks (AC-41): four required values and the optional Pocket ID group.
        self.assertEqual(list(keys), ["CF_TUNNEL_TOKEN", "KOMODO_ADMIN_USERNAME", "KOMODO_ADMIN_PASSWORD", "KOMODO_URL",
                                      "POCKET_ID_URL", "KOMODO_OIDC_CLIENT_ID", "KOMODO_OIDC_CLIENT_SECRET"])
        self.assertIn("install token", keys["CF_TUNNEL_TOKEN"])
        self.assertNotIn("Never commit", keys["CF_TUNNEL_TOKEN"])

    def test_env_round_trip_keeps_equals_signs_and_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "secrets.env"
            values = {"CF_TUNNEL_TOKEN": "eyJhIjoi==abc", "NOTIFY_URL": "telegram://t@telegram?chats=1&x=2"}
            wizard.write_env(path, values | {"POCKET_ID_URL": ""})
            self.assertEqual(wizard.read_env(path), values)   # empty values aren't written (AC-41)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)


class FakeUI:
    """Answers prompts from a list, in order."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []

    def _next(self, text):
        self.prompts.append(text)
        return self.answers.pop(0)

    def menu(self, title, text, items, default=None):
        return self._next(text)

    def input(self, title, text, initial=""):
        return self._next(text)

    password = input

    def yesno(self, title, text):
        return self._next(text)

    def message(self, title, text):
        self.prompts.append(text)


class AskSecretsTests(unittest.TestCase):
    def test_typed_values_empty_keeps_current_and_bad_values_can_be_refused(self):
        ui = FakeUI(["type",
                     "not-a-token", False,            # CF token that doesn't look right → refused, current kept
                     "andre", "s3cret-pass",          # Komodo admin
                     "http://komodo/path", False,     # Komodo URL with http and a path → refused
                     True,                            # use Pocket ID
                     "https://id.example.com/",       # Pocket ID URL, trailing slash dropped
                     "", ""])                         # OIDC client: skipped
        result = wizard.ask_secrets(ui, {"CF_TUNNEL_TOKEN": "eyJold", "KOMODO_URL": "https://komodo.example.com"})
        self.assertEqual(result, {"CF_TUNNEL_TOKEN": "eyJold", "KOMODO_ADMIN_USERNAME": "andre",
                                  "KOMODO_ADMIN_PASSWORD": "s3cret-pass", "KOMODO_URL": "https://komodo.example.com",
                                  "POCKET_ID_URL": "https://id.example.com", "KOMODO_OIDC_CLIENT_ID": "",
                                  "KOMODO_OIDC_CLIENT_SECRET": ""})
        asked = " ".join(ui.prompts)
        for not_asked in ("RESTIC_PASSWORD", "NEXTERM_ENCRYPTION_KEY", "KOMODO_DB_PASSWORD", "WIFI_PASSPHRASE"):
            self.assertNotIn(not_asked, asked)

    def test_pocket_id_keys_are_cleared_without_asking_when_not_used(self):
        ui = FakeUI(["type", "", "", "", "", False])
        current = {"CF_TUNNEL_TOKEN": "eyJ" + "a" * 30, "KOMODO_ADMIN_USERNAME": "a", "KOMODO_ADMIN_PASSWORD": "p",
                   "KOMODO_URL": "https://komodo.example.com", "POCKET_ID_URL": "https://id.example.com"}
        result = wizard.ask_secrets(ui, current)
        self.assertEqual({k: result[k] for k in wizard.SSO_KEYS}, dict.fromkeys(wizard.SSO_KEYS, ""))
        self.assertFalse(ui.answers)   # nothing left: the Pocket ID values weren't asked


TOKEN = {"access_token": "ya29.x", "token_type": "Bearer", "refresh_token": "1//r", "expiry": "2026-11-24T10:00:00Z"}


class RcloneTests(unittest.TestCase):
    def test_authorize_blob_matches_rclone_format(self):
        blob = wizard.rclone_authorize_blob("id.apps.googleusercontent.com", "GOCSPX-s")
        self.assertNotIn("=", blob)
        decoded = json.loads(base64.b64decode(blob + "=" * (-len(blob) % 4)))
        self.assertEqual(decoded, {"client_id": "id.apps.googleusercontent.com", "client_secret": "GOCSPX-s", "scope": "drive.file"})

    def test_parses_token_as_json_base64_or_wrapped(self):
        as_json = json.dumps(TOKEN)
        as_b64 = base64.b64encode(as_json.encode()).decode().rstrip("=")
        wrapped = base64.b64encode(json.dumps({"token": as_json}).encode()).decode()
        for text in (as_json, f"  {as_json}\n", as_b64, wrapped):
            with self.subTest(text=text[:20]):
                self.assertEqual(wizard.parse_rclone_token(text)["refresh_token"], "1//r")

    def test_rejects_bad_tokens(self):
        for text in ("not a token", json.dumps({"access_token": "a"}), "{broken"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                wizard.parse_rclone_token(text)

    def test_rclone_conf(self):
        conf = wizard.render_rclone_conf("cid", "csecret", TOKEN)
        self.assertIn("[gdrive]\ntype = drive\n", conf)
        self.assertIn("scope = drive.file\n", conf)
        token_line = next(line for line in conf.splitlines() if line.startswith("token = "))
        self.assertEqual(json.loads(token_line[len("token = "):]), TOKEN)


class AskBackupTests(unittest.TestCase):
    def setUp(self):
        self._generate = wizard.generate_restic_password
        wizard.generate_restic_password = lambda: "generated-pass-ABCD"

    def tearDown(self):
        wizard.generate_restic_password = self._generate

    def test_google_drive_only_with_generated_password(self):
        ui = FakeUI([True,                        # set up backups
                     False,                       # USB disk
                     True, "cid", "csecret",      # Google Drive, client id + secret
                     "garbage", json.dumps(TOKEN),  # first paste is wrong, second is right
                     False, False,                # S3, SFTP
                     "",                          # no webhook
                     "",                          # password: generate
                     "WRONG", "ABCD"])            # confirm last 4 characters, retried until right
        backup, updates, conf = wizard.ask_backup(ui, None, {}, "")
        self.assertEqual(backup, {"destinations": [{"name": "gdrive", "type": "rclone"}]})
        self.assertEqual(updates, {"GDRIVE_CLIENT_ID": "cid", "GDRIVE_CLIENT_SECRET": "csecret",
                                   "BACKUP_WEBHOOK_URL": "", "RESTIC_PASSWORD": "generated-pass-ABCD"})
        self.assertIn("scope = drive.file", conf)
        self.assertTrue(any('rclone authorize "drive"' in p for p in ui.prompts))
        self.assertEqual(sum("generated-pass-ABCD" in p for p in ui.prompts), 2)

    def test_existing_password_is_not_asked_again(self):
        ui = FakeUI([True, False, False, True, "https://r2.example.com/", "bucket", "AK", "SK", False,
                     " https://n8n.example.com/webhook/backup "])
        backup, updates, _ = wizard.ask_backup(ui, None, {"RESTIC_PASSWORD": "kept"}, "")
        self.assertEqual(backup["destinations"], [{"name": "s3", "type": "s3", "endpoint": "https://r2.example.com", "bucket": "bucket"}])
        self.assertNotIn("RESTIC_PASSWORD", updates)
        self.assertEqual(updates["BACKUP_WEBHOOK_URL"], "https://n8n.example.com/webhook/backup")

    def test_backups_can_be_left_off(self):
        ui = FakeUI([False])
        self.assertEqual(wizard.ask_backup(ui, {"destinations": [{"name": "usb", "type": "local"}]}, {}, ""),
                         ({"destinations": []}, {}, None))

    def test_no_off_site_destination_needs_confirmation(self):
        ui = FakeUI([True, False, False, False, False, False])
        with self.assertRaises(wizard.Cancelled):
            wizard.ask_backup(ui, None, {}, "")


if __name__ == "__main__":
    unittest.main()
