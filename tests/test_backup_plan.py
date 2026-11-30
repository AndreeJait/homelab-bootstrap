import importlib.machinery
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("backup_plan", str(REPO / "bin/backup-plan"))
spec = importlib.util.spec_from_loader("backup_plan", loader)
backup_plan = importlib.util.module_from_spec(spec)
loader.exec_module(backup_plan)


def container(name, image, mounts=(), labels=None, running=True):
    return {"Name": "/" + name, "Config": {"Image": image, "Labels": labels or {}}, "State": {"Running": running},
            "Mounts": [{"Type": t, "Source": s, "Destination": d} for t, s, d in mounts]}


def every_folder(path):
    return True


class DetectKindTests(unittest.TestCase):
    def test_database_images(self):
        cases = {
            "postgres:16": "postgres", "ghcr.io/ferretdb/postgres-documentdb@sha256:abc": "postgres",
            "postgis/postgis:16-3.4": "postgres", "timescale/timescaledb:latest-pg16": "postgres",
            "mysql:8": "mysql", "mariadb:11": "mysql", "bitnami/mariadb": "mysql",
            "mongo:7": "mongo", "redis:7-alpine": "redis", "valkey/valkey:8": "redis",
        }
        for image, kind in cases.items():
            with self.subTest(image=image):
                self.assertEqual(backup_plan.detect_kind(image), kind)

    def test_tools_and_apps_are_not_databases(self):
        for image in ("prometheuscommunity/postgres-exporter", "mongo-express", "dpage/pgadmin4", "adminer",
                      "rediscommander/redis-commander", "redis/redisinsight", "ghcr.io/ferretdb/ferretdb:2.7.0",
                      "n8nio/n8n", "minio/minio", "nexterm/aio"):
            with self.subTest(image=image):
                self.assertIsNone(backup_plan.detect_kind(image))


class PlanTests(unittest.TestCase):
    def plan(self, containers, always=()):
        return backup_plan.plan(containers, always, is_dir=every_folder)

    def test_bind_mounts_and_volumes_are_backed_up_system_paths_are_not(self):
        result = self.plan([container("n8n", "n8nio/n8n", [
            ("bind", "/home/andre/repo_data/n8n", "/home/node/.n8n"),
            ("volume", "/var/lib/docker/volumes/n8n_files/_data", "/files"),
            ("bind", "/var/run/docker.sock", "/var/run/docker.sock"),
            ("bind", "/etc/localtime", "/etc/localtime"),
            ("bind", "/proc", "/host/proc"),
            ("tmpfs", "", "/tmp"),
        ])])
        self.assertEqual(result["paths"], ["/home/andre/repo_data/n8n", "/var/lib/docker/volumes/n8n_files/_data"])
        self.assertEqual(result["dumps"], [])

    def test_running_database_is_dumped_and_its_data_folder_left_to_the_dump(self):
        result = self.plan([
            container("db-postgres", "postgres:16", [("bind", "/home/andre/repo_data/postgres", "/var/lib/postgresql/data"),
                                                     ("bind", "/home/andre/repo_data/initdb", "/docker-entrypoint-initdb.d")]),
            container("db-redis", "redis:7", [("bind", "/home/andre/repo_data/redis", "/data")]),
        ])
        self.assertEqual(result["dumps"], [{"container": "db-postgres", "kind": "postgres", "dir": ""},
                                           {"container": "db-redis", "kind": "redis", "dir": ""}])
        # Redis's dump.rdb lives in its data folder, so that one is kept.
        self.assertEqual(result["paths"], ["/home/andre/repo_data/initdb", "/home/andre/repo_data/redis"])

    def test_stopped_database_files_are_copied_instead(self):
        result = self.plan([container("old-db", "mysql:8", [("bind", "/srv/old/mysql", "/var/lib/mysql")], running=False)])
        self.assertEqual(result, {"paths": ["/srv/old/mysql"], "excludes": [], "dumps": []})

    def test_dumped_database_inside_an_always_folder_is_excluded(self):
        result = self.plan([container("komodo-postgres", "ghcr.io/ferretdb/postgres-documentdb@sha256:x",
                                      [("bind", "/srv/homeserver/data/komodo/postgres", "/var/lib/postgresql/data")])],
                           always=["/srv/homeserver/data"])
        self.assertEqual(result["paths"], ["/srv/homeserver/data"])
        self.assertEqual(result["excludes"], ["/srv/homeserver/data/komodo/postgres"])

    def test_labels_opt_out_exclude_and_mark_sqlite(self):
        result = self.plan([
            container("backrest", "garethgeorge/backrest", [("bind", "/srv/homeserver/backrest/data", "/data")],
                      labels={"homeserver.backup": "false"}),
            container("app", "example/app", [("bind", "/srv/app/data", "/data"), ("bind", "/srv/app/cache", "/cache")],
                      labels={"homeserver.backup.exclude": "/cache"}),
            container("nexterm", "nexterm/aio", [("bind", "/srv/homeserver/data/nexterm", "/app/data")],
                      labels={"homeserver.backup.db": "sqlite", "homeserver.backup.db.dir": "/srv/homeserver/data/nexterm"}),
        ])
        self.assertEqual(result["paths"], ["/srv/app/data", "/srv/homeserver/data/nexterm"])
        self.assertEqual(result["dumps"], [{"container": "nexterm", "kind": "sqlite", "dir": "/srv/homeserver/data/nexterm"}])

    def test_nested_and_duplicate_folders_collapse(self):
        result = self.plan([container("a", "x", [("bind", "/srv/homeserver/data/a", "/a")]),
                            container("b", "x", [("bind", "/srv/homeserver/data/a/", "/b")])],
                           always=["/srv/homeserver/data"])
        self.assertEqual(result["paths"], ["/srv/homeserver/data"])

    def test_single_files_and_the_backup_disk_are_skipped(self):
        containers = [container("a", "x", [("bind", "/srv/app/config.yml", "/config.yml"),
                                           ("bind", "/mnt/backup", "/backup")])]
        result = backup_plan.plan(containers, (), is_dir=lambda path: not path.endswith(".yml"))
        self.assertEqual(result["paths"], [])


if __name__ == "__main__":
    unittest.main()
