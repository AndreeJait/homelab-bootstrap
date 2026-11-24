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

    def test_gate_routes_every_web_app_to_a_real_container(self):
        caddyfile = (REPO / "stacks/gate/Caddyfile").read_text()
        routes = dict(re.findall(r"@(\w+) header_regexp Host \^(\w+)\\\.", caddyfile))
        targets = re.findall(r"handle @(\w+) \{\s*reverse_proxy ([\w-]+):(\d+)", caddyfile)
        containers = {name: service for stack in STACKS for name, service in services(stack).items()}
        self.assertEqual(set(routes), {"home", "beszel", "uptime", "logs", "dockge", "backup"})
        self.assertEqual(set(routes), {matcher for matcher, _, _ in targets})
        for matcher, container, port in targets:
            with self.subTest(route=routes[matcher]):
                self.assertIn(container, containers)
        # Every app with a web UI is behind the gate; the rest have none.
        no_web_ui = {"cloudflared", "watchtower", "gate", "beszel-agent"}
        self.assertEqual({c for _, c, _ in targets}, set(containers) - no_web_ui)
        self.assertIn("basic_auth", caddyfile)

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
        computed = {"GATE_PASSWORD_HASH"}  # made by the stacks role from GATE_PASSWORD
        for keys in STACKS_DEFAULTS["stacks_env"].values():
            for key in set(keys) - computed:
                self.assertRegex(example, rf"(?m)^{key}=")


if __name__ == "__main__":
    unittest.main()
