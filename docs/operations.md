# Operations

## The `homeserver` command

| Command | What it does |
| --- | --- |
| `sudo homeserver status` | Network, services, containers, last apply and last backup |
| `sudo homeserver apply` | Pull this repo (when it has an upstream) and run the playbook. Safe to repeat |
| `sudo homeserver setup [network\|data\|secrets\|backup]` | Answer the setup questions again (all, or one section), then apply |
| `sudo homeserver confirm-network` | Keep new network settings; without it they roll back after 3 minutes |
| `sudo homeserver update` | Pull new images for the base apps, restart what changed, prune old images |
| `sudo homeserver backup [--plan]` | Dump databases and back up to every destination now (`--plan`: only show what would be backed up) |
| `sudo homeserver backup-info` | Repository URIs and password, for Backrest |
| `sudo homeserver db-dump` | Only dump the labelled databases |
| `sudo homeserver restore [destination]` | Restore app data, Komodo stacks and databases from a snapshot |
| `sudo homeserver docker repair` | Fix Docker networking (leftover bridges and firewall rules); keeps everything |
| `sudo homeserver docker reinstall --force` | Remove Docker completely, reboot, install it again and start the apps |
| `sudo homeserver reset …` | Wipe back to fresh Ubuntu, reboot, then set everything up again |
| `sudo homeserver clean …` | Empty or delete chosen folders only |
| `homeserver logs [provision\|setup\|backup\|update\|reset\|clean\|docker]` | Show a log from `/var/log/homeserver` |

Only one `homeserver` command runs at a time. If another one holds the lock, the error shows which process it is and how to follow or stop it.

## Where things live

| Path | Contents |
| --- | --- |
| `/opt/homeserver` | This repository (owned by root) |
| `/etc/homeserver/host.yml` | Setup answers (network, data disk, backup destinations) |
| `/etc/homeserver/secrets.env` | Secrets and generated keys (0600) |
| `/etc/homeserver/restic/`, `/etc/homeserver/rclone/` | Backup repository settings and the Google Drive login |
| `/srv/homeserver/stacks/<app>` | The base apps' compose files and `.env`, written by `apply` |
| `/srv/homeserver/komodo` | Stacks and repos you create in Komodo |
| `/srv/homeserver/data/<app>` | App data |
| `/srv/homeserver/backups/db` | Database dumps taken before each backup |
| `/srv/homeserver/restore` | Where Backrest puts restored files |
| `/var/log/homeserver` | Logs for every command |

## Backups

Backups are **optional**. The setup asks "Set up backups?". If you answer no, nothing is backed up and `homeserver status` shows `Backups: off`. Turn them on any time with `sudo homeserver setup backup`.

When backups are on, `homeserver-backup.timer` runs every night at 02:00:

1. **Find what to back up.** Docker is asked about every container, running or stopped (`bin/backup-plan`).
2. **Dump the databases.** Every running database container is found by its image:

   | Image | Dump |
   | --- | --- |
   | `postgres`, `postgis`, `timescale`, `documentdb` | `pg_dumpall` |
   | `mysql`, `mariadb` | `--all-databases --single-transaction` |
   | `mongo` | `mongodump --archive` |
   | `redis`, `valkey` | `SAVE` (writes `dump.rdb` into its data folder) |

   Credentials come from the container's own environment (`POSTGRES_USER`, `MYSQL_ROOT_PASSWORD`, `MONGO_INITDB_ROOT_*`, `REDIS_PASSWORD`).
3. **Back up the files** with restic, encrypted, to **every** destination:
   - every bind-mounted folder and named volume of every container
   - `/srv/homeserver/data` and `/srv/homeserver/komodo`
   - the dumps, `host.yml` and `secrets.env`

   A dumped database's own data folder is skipped, because the dump covers it and a live copy isn't consistent. System paths, single files, the Docker socket and the backup disk are always skipped.
4. **Keep and prune.** Keep 7 daily, 4 weekly and 6 monthly snapshots; free the space on Sundays.
5. **Report.** If `BACKUP_WEBHOOK_URL` is set, POST the result there (see below).

Check what would be backed up, without backing up:

```bash
sudo homeserver backup --plan
```

### Opting out, excluding, SQLite

You don't have to do anything for a new app: the next night it is found and backed up. Use labels in a stack's compose file only for exceptions:

```yaml
services:
  cache:
    labels:
      homeserver.backup: "false"                        # skip this container completely
  app:
    labels:
      homeserver.backup.exclude: /app/cache,/app/tmp    # skip these mounts (container or host path)
  notes:
    labels:
      homeserver.backup.db: sqlite                      # SQLite can't be detected from the image
      homeserver.backup.db.dir: /srv/homeserver/data/notes   # host folder with its *.db files
```

`homeserver.backup.db: postgres|mysql|mongo|redis` also forces a dump when the image name doesn't give it away.

### Destinations and the password

Destinations are chosen in the wizard: a USB disk, Google Drive, S3-compatible storage (Cloudflare R2, Backblaze B2, AWS S3, MinIO) and/or SFTP. If one fails, for example the USB disk is unplugged, the others still run.

**The restic password is the only key to the backups.** Keep it in a password manager, outside the server. For S3 or Google Drive, keep those credentials there too.

### Knowing when backups stop

- `homeserver status` and the SSH login message warn when backups are on and nothing succeeded for 36 hours.
- **Webhook (optional):** set `BACKUP_WEBHOOK_URL` in the backup step to get every run as JSON:

  ```json
  {"host": "home", "result": "failed", "failed": ["gdrive"], "started": "2026-12-01T02:00:01+07:00",
   "finished": "2026-12-01T02:07:45+07:00"}
  ```

  For example, an n8n workflow (*Webhook* → *IF result = failed* → *Telegram*) can message you. If the webhook can't be reached, the backup still counts as done.

### Restore

```bash
sudo homeserver restore            # asks for the destination and the snapshot (default: latest)
```

1. It stops every running container.
2. It puts back every folder in the snapshot.
3. It loads the database dumps back (Postgres, MySQL, Mongo, SQLite).
4. It starts the containers again.

`/etc/homeserver` is not overwritten. Its saved copy goes to `/srv/homeserver/restore/etc-homeserver/`, so you can copy back what you need. You confirm the restore by typing the hostname.

To get back a single file, use Backrest (`https://backup.<domain>`, shown only while backups are on) or `restic` directly.

**Try a restore** once after setup and then every few months. A backup you have never restored is a guess.

## Updates

- **Ubuntu security updates:** installed automatically (`unattended-upgrades`).
- **Base apps:** run `sudo homeserver update`.
  - Komodo, Nexterm, Backrest, Pocket ID and cloudflared follow their tags.
  - FerretDB and its Postgres are pinned by digest. Update those two together, by changing `stacks/komodo/compose.yaml`.
- **Your Komodo stacks:** updated from Komodo.
- **This repository:** push changes, then run `sudo homeserver apply` on the server. It pulls first when `/opt/homeserver` is a clone with an upstream. Otherwise copy the files there yourself:
  ```bash
  sudo rsync -a --delete ~/homelab-bootstrap/ /opt/homeserver/
  ```

## Docker repair and reinstall

If containers lose their network, for example after a reset, you see `Connection refused` / `i/o timeout`, or `iptables -t nat -S` shows two rules for the same subnet:

```bash
sudo homeserver docker repair
```

This stops Docker and deletes its leftover bridges (`docker0`, `br-…`), veth links and firewall rules; ufw's rules stay. Then it starts Docker and runs `apply`. Images, containers, volumes and data are kept.

If that isn't enough:

```bash
sudo homeserver docker reinstall --force     # asks for the hostname; --confirm <hostname> to skip
```

This stops every app, purges Docker and containerd, and deletes `/var/lib/docker`, `/var/lib/containerd` and `/etc/docker`. That means **all containers, images and named volumes are lost**; bind-mounted folders are kept. Then it **reboots**, so no network state survives in the kernel. After boot, `homeserver-after-boot.service` installs Docker again, starts the base apps and tries the stacks in `/srv/homeserver/komodo`. Stacks that are built in Komodo need a **Deploy** there. Follow it with `homeserver logs docker`.

## Reset and clean

`reset` turns the laptop back into a fresh Ubuntu and then sets it up again.

```bash
sudo homeserver reset --dry-run                      # show the plan, change nothing
sudo homeserver reset                                # folder picker, optional backup, type the hostname
sudo homeserver reset --reconfigure                  # …and ask the setup questions again afterwards
sudo homeserver reset --confirm=<hostname>           # no questions: default folder actions, no backup
sudo homeserver reset --keep /home/<user>/projects   # override the action for one folder
```

**What the reset removes:**
- every container, image, volume and Docker network, including the leftover bridges and NAT rules; the reset ends with a **reboot**, so nothing stays in the kernel
- Docker and containerd themselves, and their data
- packages installed since the original install, compared with the installer's package list
- changed package config files, which go back to the package version
- services, timers and cron jobs that didn't come from a package
- firewall rules
- other user accounts

**Your folders:** a picker offers every folder in `/srv`, `/srv/homeserver`, `/opt`, `/data`, `/mnt` and your home folder (not hidden ones). For each folder you choose **keep**, **clean** (empty it) or **remove**. The defaults only clean or remove.

**What the reset keeps:**
- the account that ran `sudo`, with its `~/.ssh` and hidden folders
- SSH access
- the network settings
- `/etc/homeserver` (answers and secrets)
- `/opt/homeserver`
- the backup disk

**Backup first:** answer yes when asked, or pass `--backup-to DIR`. A `.tar.gz` of everything being cleaned or removed, plus `/etc/homeserver`, is written there first.

**While it runs:** the wipe runs as its own systemd unit, so it continues if your SSH session drops. At the end the server reboots, and the setup runs again after boot. Follow it with `homeserver logs reset`; it finishes with `=== reset result ok`. Run a reset over LAN SSH, not through the tunnel, because the tunnel goes down during the reset.

**Before resetting:** commit any change to this repo first. The reset runs `git clean -fdx` in `/opt/homeserver`, which deletes files that aren't committed.

`clean` runs only the folder picker part, with the same options and no reset.
