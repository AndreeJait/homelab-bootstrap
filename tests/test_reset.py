"""Unit tests for bin/reset. Run: python3 -B -m unittest discover -s tests"""
import importlib.machinery
import importlib.util
import os
import pwd
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_loader = importlib.machinery.SourceFileLoader("reset", str(REPO / "bin" / "reset"))
_spec = importlib.util.spec_from_loader("reset", _loader)
reset = importlib.util.module_from_spec(_spec)
_loader.exec_module(reset)

DPKG_STATUS = """Package: openssh-server
Status: install ok installed
Version: 1:9.6p1

Package: vim
Status: install ok installed

Package: removed-thing
Status: deinstall ok config-files

Package: ubuntu-server
Status: install ok installed
"""


class PackageTests(unittest.TestCase):
    def test_parses_installed_packages_only(self):
        self.assertEqual(reset.parse_dpkg_status(DPKG_STATUS), {"openssh-server", "vim", "ubuntu-server"})

    def test_purges_manual_extras_but_keeps_what_reset_needs(self):
        initial = {"openssh-server", "vim", "ubuntu-server"}
        manual = ["vim", "nginx", "docker-ce:amd64", "git", "ansible-core", "linux-image-6.8.0-50-generic", "htop"]
        self.assertEqual(reset.packages_to_purge(manual, initial), ["docker-ce", "htop", "nginx"])

    def test_changed_conffiles(self):
        out = ("??5??????   c /etc/systemd/logind.conf\n"
               "missing     c /etc/default/grub\n"
               "??5??????     /usr/lib/x/not-a-conffile\n")
        self.assertEqual(reset.changed_conffiles(out), ["/etc/systemd/logind.conf", "/etc/default/grub"])


class UserTests(unittest.TestCase):
    def test_removes_regular_users_except_admin(self):
        entries = [("root", 0), ("andree", 1000), ("guest", 1001), ("old", 1500), ("nobody", 65534), ("svc", 999)]
        self.assertEqual(reset.users_to_remove(entries, 1000), ["guest", "old"])

    def test_keeps_the_sudo_user_even_when_it_is_not_uid_1000(self):
        # A laptop set up by hand: the installer's account (1000) is someone else, the owner is 1001.
        entries = [("ubuntu", 1000), ("andree", 1001), ("guest", 1002)]
        self.assertEqual(reset.users_to_remove(entries, 1001), ["guest", "ubuntu"])

    def test_admin_is_the_account_that_ran_sudo(self):
        me = pwd.getpwuid(os.getuid())
        old = os.environ.get("SUDO_USER")
        os.environ["SUDO_USER"] = me.pw_name
        try:
            self.assertEqual(reset.admin_account().pw_uid, me.pw_uid)
        finally:
            if old is None:
                os.environ.pop("SUDO_USER")
            else:
                os.environ["SUDO_USER"] = old


class RefusalTests(unittest.TestCase):
    PROTECTED = ["/home/andree/.ssh", "/etc/homeserver", "/opt/homeserver", "/mnt/backup", "/var/lib/homeserver"]

    def test_refuses_protected_inside_and_parents(self):
        for path in ["/", "/home", "/home/andree", "/opt", "/opt/homeserver", "/opt/homeserver/bin",
                     "/mnt/backup", "/var", "/etc", "/etc/ssh", "/usr/local/bin", "/boot/efi", "relative/path"]:
            with self.subTest(path=path):
                self.assertIsNotNone(reset.refusal(path, self.PROTECTED))

    def test_allows_data_folders(self):
        for path in ["/srv/homeserver/data", "/home/andree/projects", "/opt/old-app", "/mnt/usb", "/var/lib/docker"]:
            with self.subTest(path=path):
                self.assertIsNone(reset.refusal(path, self.PROTECTED))

    def test_resolves_symlinks_and_dots(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "innocent"
            link.symlink_to("/etc")
            self.assertIsNotNone(reset.refusal(str(link), self.PROTECTED))
        self.assertIsNotNone(reset.refusal("/srv/../etc/homeserver", self.PROTECTED))

    def test_mount_point_is_emptied_not_removed(self):
        self.assertEqual(reset.effective_action("remove", True), "clean")
        self.assertEqual(reset.effective_action("remove", False), "remove")
        self.assertEqual(reset.effective_action("keep", True), "keep")


class FolderActionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for path in ["data/app1/db.sqlite", "data/app2/x", "data/.hidden", "old/a/b", "old/keepme/important",
                     "projects/p1"]:
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("x")
        (self.root / "old/link-to-projects").symlink_to(self.root / "projects")

    def tearDown(self):
        self.tmp.cleanup()

    def folder(self, path, action):
        return {"path": str(self.root / path), "action": action}

    def test_clean_empties_but_keeps_the_folder(self):
        reset.apply_folder_actions([self.folder("data", "clean")])
        self.assertTrue((self.root / "data").is_dir())
        self.assertEqual(list((self.root / "data").iterdir()), [])

    def test_remove_deletes_the_folder_without_following_symlinks(self):
        reset.apply_folder_actions([self.folder("old", "remove")])
        self.assertFalse((self.root / "old").exists())
        self.assertTrue((self.root / "projects/p1").exists())

    def test_more_specific_path_wins(self):
        reset.apply_folder_actions([self.folder("old", "remove"), self.folder("old/keepme", "keep"),
                                    self.folder("data", "clean"), self.folder("data/app2", "keep")])
        self.assertTrue((self.root / "old/keepme/important").exists())
        self.assertFalse((self.root / "old/a").exists())
        self.assertTrue((self.root / "data/app2/x").exists())
        self.assertFalse((self.root / "data/app1").exists())
        self.assertFalse((self.root / "data/.hidden").exists())

    def test_keep_and_missing_folders_are_left_alone(self):
        reset.apply_folder_actions([self.folder("projects", "keep"), self.folder("does-not-exist", "remove")])
        self.assertTrue((self.root / "projects/p1").exists())


class RenderPlanTests(unittest.TestCase):
    def test_reset_plan_mentions_every_part(self):
        plan = {"mode": "reset", "hostname": "homeserver", "admin": "andree", "backup_to": "/media/usb", "reconfigure": False,
                "folders": [{"path": "/srv/homeserver/data", "chosen": "remove", "action": "clean", "mount": True, "size": "2G"}],
                "containers": 7, "users": ["guest"], "package_baseline": "installer", "packages": ["nginx"],
                "conffiles": {"systemd": ["/etc/systemd/logind.conf"]}, "units": ["/etc/systemd/system/x.service"], "cron": []}
        text = reset.render_plan(plan)
        for expected in ["clean  /srv/homeserver/data", "never unmounted", "7 containers", "guest", "nginx",
                         "/etc/systemd/logind.conf", "x.service", "/media/usb", "your account (andree)", "`homeserver apply`"]:
            self.assertIn(expected, text)

    def test_missing_installer_list_means_no_package_purge(self):
        plan = {"mode": "reset", "hostname": "h", "admin": "andree", "backup_to": "", "reconfigure": True, "folders": [],
                "containers": 0, "users": [], "package_baseline": "missing", "packages": [], "conffiles": {},
                "units": [], "cron": []}
        text = reset.render_plan(plan)
        self.assertIn("NOT purged", text)
        self.assertIn("reboots", text)
        self.assertIn("setup questions start again", text)

    def test_clean_plan_lists_folders_only(self):
        plan = {"mode": "clean", "hostname": "h", "backup_to": "", "folders": [
            {"path": "/srv/homeserver/komodo", "chosen": "clean", "action": "clean", "mount": False, "size": "1M"}]}
        text = reset.render_plan(plan)
        self.assertIn("/srv/homeserver/komodo", text)
        self.assertNotIn("Docker", text)


if __name__ == "__main__":
    unittest.main()
