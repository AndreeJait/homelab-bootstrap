"""Rules every default stack must follow. Run: python3 -B -m unittest discover -s tests"""
import re
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
STACKS = sorted(p.parent for p in (REPO / "stacks").glob("*/compose.yaml"))
STACKS_DEFAULTS = yaml.safe_load((REPO / "ansible/roles/stacks/defaults/main.yml").read_text())
ALWAYS_IN_ENV = {"TZ", "HOMESERVER_DATA"}


def services(stack):
    return yaml.safe_load((stack / "compose.yaml").read_text())["services"]


GENERATED = set(yaml.safe_load((REPO / "ansible/roles/base/defaults/main.yml").read_text())["base_generated_secrets"])

class StackRules(unittest.TestCase):
    def test_every_enabled_stack_exists(self):
        names = {s.name for s in STACKS}
        for name in STACKS_DEFAULTS["stacks_enabled"] + list(STACKS_DEFAULTS["stacks_env"]):
            self.assertIn(name, names)

    def test_no_service_publishes_ports(self):
        # Apps are reached only through the tunnel container on the homeserver network (AC-8).
        for stack in STACKS:
            for name, service in services(stack).items():
                with self.subTest(stack=stack.name, service=name):
                    self.assertNotIn("ports", service)
                    self.assertNotIn("network_mode", service)

    def test_every_service_is_on_the_homeserver_network(self):
        for stack in STACKS:
            compose = yaml.safe_load((stack / "compose.yaml").read_text())
            with self.subTest(stack=stack.name):
                self.assertEqual(compose.get("networks"), {"homeserver": {"external": True}})
                for name, service in compose["services"].items():
                    self.assertEqual(service.get("networks"), ["homeserver"], name)

    def test_tunnel_targets_in_comments_match_container_names(self):
        # The tunnel comment lists where Cloudflare hostnames point; each app marks its own target.
        targets = {}
        for stack in STACKS:
            for host, port in re.findall(r"tunnel target: http://([\w-]+):(\d+)", (stack / "compose.yaml").read_text()):
                targets[host] = port
                self.assertIn(host, services(stack))
        self.assertEqual(targets, {"komodo-core": "9120", "nexterm": "6989", "backrest": "9898", "pocket-id": "1411"})
        tunnel = (REPO / "stacks/tunnel/compose.yaml").read_text()
        for host, port in targets.items():
            self.assertIn(f"http://{host}:{port}", tunnel)

    def test_komodo_periphery_root_is_the_same_path_inside_and_out(self):
        periphery = services(REPO / "stacks/komodo")["komodo-periphery"]
        root = periphery["environment"]["PERIPHERY_ROOT_DIRECTORY"]
        self.assertIn(f"{root}:{root}", periphery["volumes"])
        self.assertEqual(root, "/srv/homeserver/komodo")

    def test_generated_secrets_are_never_asked(self):
        example = (REPO / "secrets.env.example").read_text()
        for key in GENERATED:
            self.assertNotRegex(example, rf"(?m)^{key}=")

    def test_containers_restart_and_have_fixed_names(self):
        for stack in STACKS:
            for name, service in services(stack).items():
                with self.subTest(stack=stack.name, service=name):
                    self.assertEqual(service.get("restart"), "unless-stopped")
                    self.assertEqual(service.get("container_name"), name)

    def test_every_compose_variable_is_written_to_the_stack_env(self):
        for stack in STACKS:
            used = set(re.findall(r"\$\{(\w+)\}", (stack / "compose.yaml").read_text()))
            provided = ALWAYS_IN_ENV | set(STACKS_DEFAULTS["stacks_env"].get(stack.name, []))
            with self.subTest(stack=stack.name):
                self.assertEqual(used - provided, set())

    def test_sqlite_backup_labels_point_at_a_mounted_folder(self):
        # `homeserver db-dump` reads the folder on the host, so it must be one the container writes to.
        for stack in STACKS:
            for name, service in services(stack).items():
                labels = service.get("labels", {})
                if labels.get("homeserver.backup.db") != "sqlite":
                    continue
                sources = [volume.split(":")[0] for volume in service.get("volumes", [])]
                with self.subTest(stack=stack.name, service=name):
                    self.assertIn(labels["homeserver.backup.db.dir"], sources)

    def test_stack_env_keys_are_asked_by_the_wizard(self):
        example = (REPO / "secrets.env.example").read_text()
        computed = {"SERVER_NAME", "KOMODO_OIDC_ENABLED"} | GENERATED  # derived by the stacks / base role
        for keys in STACKS_DEFAULTS["stacks_env"].values():
            for key in set(keys) - computed:
                self.assertRegex(example, rf"(?m)^{key}=")


if __name__ == "__main__":
    unittest.main()
