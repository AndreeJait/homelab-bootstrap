# homelab-bootstrap

Turn any spare x86 laptop into the same home server, every time.

(Installed on the server as `/opt/homeserver`, run with the `homeserver` command.)

It is plain **Ubuntu Server LTS**, set up from this repository with **Ansible**. Install Ubuntu with the USB installer this repo builds, or adopt a server you installed yourself. A short setup wizard then asks a few questions, and the server ends up with:

- a static IP, chosen in the wizard; it rolls back automatically if you lose the connection
- lid-closed operation: no sleep, screen off, a battery charge limit where the laptop supports it
- Docker and a firewall that allows only SSH from your LAN
- apps reachable **only through a Cloudflare Tunnel**: no app publishes a port
- optional encrypted nightly backups (USB disk, Google Drive, S3 or SFTP) that find your containers' data and databases by themselves
- one command to re-apply, update, back up, restore or reset everything

Re-running the setup is safe. A new laptop, or a reset of the current one, gets the same server back.

## Apps

| App | What for | Tunnel target |
| --- | --- | --- |
| [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) | Cloudflare Tunnel; the only way in from outside | — |
| [Komodo](https://komo.do) (+ FerretDB) | Manage containers; deploy your own stacks | `http://komodo-core:9120` |
| [Nexterm](https://github.com/gnmyt/Nexterm) | SSH / VNC / RDP in the browser | `http://nexterm:6989` |
| [Backrest](https://github.com/garethgeorge/backrest) *(only with backups on)* | Browse and restore the restic backups | `http://backrest:9898` |
| [Pocket ID](https://pocket-id.org) *(optional)* | Passkey single sign-on for Komodo and Nexterm | `http://pocket-id:1411` |
| SSH | Shell access through the tunnel | `ssh://host.docker.internal:22` |

Each app starts once its settings exist. For example, cloudflared starts when the tunnel token is set, Komodo when its admin account is set, and Pocket ID when `POCKET_ID_URL` is set. Everything you add yourself goes into Komodo as a stack.

## Quick start

**New laptop: build the installer USB** (on your Mac or a Linux machine):

```bash
cp iso.conf.example iso.conf          # hostname, admin user, your SSH public key
scripts/build-iso.sh --release 26.04  # writes build/homeserver-26.04.iso
```

Write the ISO to a USB stick and boot the laptop from it. The install is unattended. On first boot, the setup wizard opens on the laptop's screen, or on your first SSH login.

**Ubuntu already installed** (24.04 or 26.04):

```bash
ssh-copy-id <user>@<server-ip>        # the server only accepts SSH keys after setup
ssh <user>@<server-ip>
git clone git@github.com:AndreeJait/homelab-bootstrap.git ~/homelab-bootstrap && sudo ~/homelab-bootstrap/bootstrap.sh
```

Either way, you then answer the wizard: network, data disk, secrets and backups. After that, add the tunnel hostnames in Cloudflare. See [docs/apps.md](docs/apps.md).

## Everyday commands

```bash
sudo homeserver status            # network, services, last apply and last backup
sudo homeserver apply             # pull this repo and apply the configuration (safe to repeat)
sudo homeserver setup secrets     # change one section of the answers: network | data | secrets | backup
sudo homeserver update            # pull new images for the base apps
sudo homeserver backup [--plan]   # back up now (nightly at 02:00 when on); --plan shows what's included
sudo homeserver docker repair     # fix Docker networking; `docker reinstall --force` for a clean Docker
sudo homeserver restore           # restore app data, Komodo stacks and databases
sudo homeserver reset --dry-run   # show what a reset to fresh Ubuntu would do
homeserver logs [provision|setup|backup|update|reset|clean|docker]
```

## Documentation

| Doc | Contents |
| --- | --- |
| [docs/install.md](docs/install.md) | Building the USB, adopting an existing server, the setup wizard, the network rollback |
| [docs/apps.md](docs/apps.md) | Cloudflare hostnames and DNS, first login to every app, Pocket ID single sign-on, adding your own stacks |
| [docs/operations.md](docs/operations.md) | Commands, folders, backups (discovery, labels, webhook) and restore, updates, Docker repair, reset and clean |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Problems found on real hardware and how to fix them |
| [specs/home-server-os/](specs/home-server-os/) | Requirements (acceptance criteria), design decisions, task log |

## Repository layout

```
bin/homeserver          the `homeserver` command (installed to /usr/local/bin)
bin/setup-wizard        the setup questions (Python, whiptail with a plain-text fallback)
bin/reset               reset / clean: plan, folder picker, wipe
bin/backup-plan         finds what to back up and dump from `docker inspect`
bootstrap.sh            adopts an existing Ubuntu Server
scripts/build-iso.sh    builds the unattended installer ISO
autoinstall/            Ubuntu autoinstall template used by the ISO
ansible/                site.yml + roles: base, power, firewall, docker, folders, stacks, backup
stacks/                 one Docker Compose project per base app
system/                 systemd units and the login hook
secrets.env.example     every secret and setting the wizard asks for
tests/                  unit tests (wizard, reset, stack rules)
specs/                  the feature spec
legacy/                 the old hand-written netplan script, kept for reference
```

## Development

```bash
git config core.hooksPath .githooks   # once per clone: blocks committing secrets

python3 -B -m unittest discover -s tests
shellcheck bin/homeserver scripts/build-iso.sh system/homeserver-profile.sh bootstrap.sh .githooks/pre-commit
cd ansible && ansible-playbook --syntax-check -i localhost, site.yml && ansible-lint --profile production site.yml
```

Rules the tests enforce for `stacks/`:
- no `ports:` and no `network_mode:`
- every service is on the external `homeserver` network
- every tunnel target named in a comment matches a real container

Never commit `secrets.env`, `iso.conf` or anything in `build/`; `.gitignore` and the pre-commit hook block them.
