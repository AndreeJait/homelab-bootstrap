# Installing

There are two ways to get a server: install Ubuntu from the USB stick this repo builds, or adopt an Ubuntu Server you already installed. Both end in the same setup wizard.

## Option A: new laptop, from the installer USB

Requirements: an x86-64 laptop, a USB stick of 4 GB or more, and Docker or `xorriso` on the machine you build on.

```bash
cp iso.conf.example iso.conf       # SERVER_HOSTNAME, ADMIN_USER, SSH_PUBKEY (your public key)
scripts/build-iso.sh --release 26.04
```

- The script asks for the admin password. Only its hash goes onto the ISO.
- It downloads the official Ubuntu Server ISO, checks it, and adds an unattended install configuration.
- The result is `build/homeserver-<release>.iso`. It holds **no secrets**, so it can be shared.
- By default the installer stops on one screen: you confirm which disk gets wiped. Build with `--yes-wipe` only for a stick that should wipe the first disk without asking.

Write the ISO to a USB stick (balenaEtcher, or `dd`), boot the laptop from it, and confirm the disk. When the install finishes, the laptop reboots into the setup wizard.

## Option B: Ubuntu Server already installed

Supported: Ubuntu Server 24.04 and 26.04.

```bash
# from your own machine: the server only accepts SSH keys once setup has run
ssh-copy-id <user>@<server-ip>
ssh <user>@<server-ip>

# on the server
git clone git@github.com:AndreeJait/homelab-bootstrap.git ~/homelab-bootstrap
sudo ~/homelab-bootstrap/bootstrap.sh
```

`bootstrap.sh` installs only what the `homeserver` command needs (git, ansible-core, whiptail, PyYAML). It copies the repo to `/opt/homeserver` (owned by root) and links `/usr/local/bin/homeserver`, then offers to start the setup.

You can also run it straight from the repository:

```bash
curl -fsSL <raw URL of bootstrap.sh> | sudo REPO_URL=<git URL> bash
```

When `/opt/homeserver` is a git clone with an upstream branch, `homeserver apply` pulls the latest version before applying.

## The setup wizard

It starts on its own: on the laptop's screen at first boot, or on the next SSH login until setup is done. You can always run it yourself, all of it or one section at a time:

```bash
sudo homeserver setup                       # every section
sudo homeserver setup network|data|secrets|backup
```

Answers are saved in `/etc/homeserver/host.yml` and secrets in `/etc/homeserver/secrets.env` (mode 0600). Re-running a section shows the saved values as defaults. The last screen is a summary; when you confirm it, the Ansible playbook runs. Its log is `homeserver logs provision`.

### 1. Network

- Pick the network port. Ethernet is recommended; for Wi-Fi it also asks for the network name and password.
- Choose **DHCP** or **static**. The static values are pre-filled from the current lease. The suggested address is `.200` on your subnet, and the wizard checks with `arping` that nobody uses it.
- The change **rolls back after 3 minutes** unless you confirm it, so a typo can't lock you out.
  - If your SSH session survives the change, the wizard asks you to confirm.
  - If the new address drops your SSH session, reconnect on the new address and run `sudo homeserver confirm-network`. That confirms the network and continues the setup where it stopped.

### 2. App data

App data lives in `/srv/homeserver/data`. Keep it on the system disk, or choose a second disk. A second disk can be formatted as ext4; you must type its name to confirm. It is mounted by UUID.

### 3. Secrets

Type or paste each value, or load a filled-in `secrets.env` from the top folder of a USB stick. Only these are asked:

| Key | Needed for |
| --- | --- |
| `CF_TUNNEL_TOKEN` | cloudflared. Get it from Cloudflare Zero Trust → Networks → Tunnels → your tunnel → install token |
| `KOMODO_ADMIN_USERNAME`, `KOMODO_ADMIN_PASSWORD` | Komodo's first admin account |
| `KOMODO_URL` | The address you open Komodo at, e.g. `https://komodo.example.com` |

Then the wizard asks **"Use Pocket ID single sign-on?"**. Only if you say yes does it ask `POCKET_ID_URL` (e.g. `https://id.example.com`) and the Komodo OIDC client ID and secret. Leave the client ID and secret empty until Pocket ID runs and the client exists.

Empty values aren't saved, so `/etc/homeserver/secrets.env` holds only what you use. Other values are asked on their own screens, and only when you use them: the Wi-Fi password on the network screen, the backup password and destination keys on the backup screen.

The apps' internal keys are generated once by `homeserver apply` and kept:
- `KOMODO_DB_PASSWORD`
- `KOMODO_JWT_SECRET`
- `KOMODO_WEBHOOK_SECRET`
- `NEXTERM_ENCRYPTION_KEY`
- `POCKET_ID_ENCRYPTION_KEY`

They are part of the backup. Without `NEXTERM_ENCRYPTION_KEY`, Nexterm's saved credentials can't be read.

### 4. Backups (optional)

The first question is **"Set up backups?"**. Answer no and nothing is backed up; you can run `sudo homeserver setup backup` later.

If you answer yes, choose the destinations:
- **USB disk:** a dedicated disk, mounted at `/mnt/backup` when plugged in.
- **Google Drive:** needs your own Google OAuth client, of type "Desktop app", and the app must be *published*. In testing mode Google expires the login after a week. The wizard prints an `rclone authorize` command to run on a machine with a browser, then you paste the result back.
- **S3-compatible:** Cloudflare R2, Backblaze B2, AWS S3, Wasabi or MinIO.
- **SFTP:** another machine over SSH.

Then:
- **Webhook (optional):** a URL that gets each run's result, e.g. an n8n workflow that messages you on Telegram.
- **restic password:** type one, or leave it empty to generate one. **Save it in a password manager**: no backup can be restored without it. To check you saved it, you type its last 4 characters.

What gets backed up is found automatically; see [operations.md](operations.md#backups).

## What the setup changes

| Area | Result |
| --- | --- |
| Base | Timezone, unattended security updates, SSH keys only (no passwords) |
| Power | Lid switch ignored, sleep targets masked, console blanks after 60 s from the next boot, battery charge limit where the hardware supports it |
| Firewall | ufw: incoming traffic denied, except SSH from your LAN and from the Docker network (for SSH through the tunnel); outgoing traffic allowed |
| Docker | Docker Engine and compose from Docker's apt repository; small log files; your user in the `docker` group |
| Folders | `/srv/homeserver/`: `stacks` (this repo's apps), `komodo` (your stacks), `data`, `backups`, `backrest`, `restore` |
| Apps | The stacks in `stacks/`, on the Docker network `homeserver` (`172.30.0.0/24`) |
| Backups | Only if turned on: restic repositories per destination, a timer that runs nightly at 02:00, and Backrest |

Next: [set up the apps](apps.md).
