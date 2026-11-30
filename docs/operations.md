# Operations

## The `homeserver` command

| Command | What it does |
| --- | --- |
| `sudo homeserver status` | Network, services, containers, last apply and last backup |
| `sudo homeserver apply` | Pull this repo (when it has an upstream) and run the playbook. Safe to repeat |
| `sudo homeserver setup [network\|data\|secrets\|backup]` | Answer the setup questions again (all, or one section), then apply |
| `sudo homeserver confirm-network` | Keep new network settings; without it they roll back after 3 minutes |
| `sudo homeserver update` | Pull new images for the base apps, restart what changed, prune old images |
| `sudo homeserver backup` | Dump databases and back up to every destination now |
| `sudo homeserver backup-info` | Repository URIs and password, for Backrest |
| `sudo homeserver db-dump` | Only dump the labelled databases |
| `sudo homeserver restore [destination]` | Restore app data, Komodo stacks and databases from a snapshot |
| `sudo homeserver reset …` | Wipe back to fresh Ubuntu, then set everything up again |
| `sudo homeserver clean …` | Empty or delete chosen folders only |
| `homeserver logs [provision\|setup\|backup\|update\|reset\|clean]` | Show a log from `/var/log/homeserver` |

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

**What runs when:** `homeserver-backup.timer` runs every night at 02:00.
1. It dumps the databases. Containers labelled `homeserver.backup.db: postgres|mysql|sqlite` are dumped (`pg_dumpall`, `mysqldump`, SQLite online backup).
2. It backs up the following with restic, encrypted, to **every** destination:
   - `/srv/homeserver/data`
   - `/srv/homeserver/komodo`
   - the dumps
   - `host.yml` and `secrets.env`
3. It keeps 7 daily, 4 weekly and 6 monthly snapshots, and frees the space on Sundays.

**Your own stacks:** to back up a database in a stack you add yourself, give its container the same label. For SQLite, also add `homeserver.backup.db.dir`, pointing at the mounted folder that holds the file.

**Restore:**

```bash
sudo homeserver restore            # asks for the destination and the snapshot (default: latest)
```

It stops every app, then replaces `/srv/homeserver/data`, `/srv/homeserver/komodo` and the dumps with the snapshot. Then it loads the databases back and starts the apps. You confirm by typing the hostname.

To get back a single file, use Backrest instead.

**The restic password is the only key to the backups.** Keep it outside the server, in a password manager.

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
- every container, image, volume and Docker network, including the leftover bridges and NAT rules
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

**While it runs:** the wipe runs as its own systemd unit, so it continues if your SSH session drops. Follow it with `homeserver logs reset`; it finishes with `=== reset result ok`. Run a reset over LAN SSH, not through the tunnel, because the tunnel goes down during the reset.

**Before resetting:** commit any change to this repo first. The reset runs `git clean -fdx` in `/opt/homeserver`, which deletes files that aren't committed.

`clean` runs only the folder picker part, with the same options and no reset.
