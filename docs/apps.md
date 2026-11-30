# Apps

All apps run in Docker on the network `homeserver` (`172.30.0.0/24`), and none of them publishes a port. The only way in is the Cloudflare Tunnel: the `cloudflared` container reaches each app by its container name. From your LAN you can still SSH to the server directly.

The examples use `example.com`; use your own domain.

## 1. Cloudflare Tunnel hostnames

In Cloudflare **Zero Trust → Networks → Tunnels → your tunnel → Public hostnames**, add:

| Subdomain | Type | URL |
| --- | --- | --- |
| `komodo` | HTTP | `komodo-core:9120` |
| `nexterm` | HTTP | `nexterm:6989` |
| `backup` *(only with backups on)* | HTTP | `backrest:9898` |
| `id` *(only with Pocket ID)* | HTTP | `pocket-id:1411` |
| `ssh` | SSH | `host.docker.internal:22` |

**Check the DNS record.** Every hostname needs a proxied CNAME record named after the subdomain, pointing to `<tunnel-id>.cfargotunnel.com`. Cloudflare normally creates it when you save the hostname. It doesn't always, for example when an old record with that name exists. If `nslookup <host> 1.1.1.1` answers `NXDOMAIN`, add the record yourself under **DNS → Records**, and delete any old one with the same name.

**Recommended:** in **Zero Trust → Access → Applications**, put an Access policy (e.g. your email + one-time code) in front of every hostname. For `ssh.` it's essential.

SSH from your laptop through the tunnel (needs `cloudflared` installed locally):

```
# ~/.ssh/config
Host homeserver
  HostName ssh.example.com
  ProxyCommand cloudflared access ssh --hostname %h
```

## 2. Komodo

Open `https://komodo.example.com` and log in with `KOMODO_ADMIN_USERNAME` / `KOMODO_ADMIN_PASSWORD`. Self sign-up is off.

- **Servers:** a server named after your hostname appears and turns green within a minute. The Periphery agent connects *out* to Core over the Docker network (`ws://komodo-core:9120`), so nothing listens for it.
- **Database:** FerretDB on PostgreSQL (`postgres-documentdb`), so the CPU doesn't need AVX. The two images are pinned as a pair; update them together. Postgres is dumped before every backup.
- **Your own apps:** create them under **Stacks**. Their files live in `/srv/homeserver/komodo`, the same path inside and outside the Periphery container. For the tunnel to reach an app, put it on the shared network and don't publish ports:

  ```yaml
  services:
    myapp:
      image: ...
      networks: [homeserver]
  networks:
    homeserver:
      external: true
  ```

  Then add a tunnel hostname that points to `myapp:<port>`. Keep data the app must keep in a bind-mounted folder under `/srv/homeserver/data/<app>` so the nightly backup includes it.
- **Updates:** Komodo updates the stacks you create in it. `sudo homeserver update` updates the base apps from this repo.

## 3. Nexterm

Open `https://nexterm.example.com`. The first visit creates the admin account.

To manage this server from Nexterm, give it its own SSH key; the server doesn't accept passwords.

```bash
ssh-keygen -t ed25519 -f ~/nexterm_key -N "" -C nexterm
cat ~/nexterm_key.pub >> ~/.ssh/authorized_keys
chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys
cat ~/nexterm_key            # paste this private key into a Nexterm identity
```

Add a server with host `host.docker.internal`, port `22`, your username and that identity. Once it connects, delete `~/nexterm_key*`. Nexterm stores keys encrypted with `NEXTERM_ENCRYPTION_KEY`.

## 4. Backrest (only when backups are on)

Open `https://backup.example.com`. The first visit asks for an instance name and a login.

Backrest is only a window onto the backups; the nightly backup itself runs on the host. Connect each destination once:

```bash
sudo homeserver backup-info   # prints each repository URI and the password; run it only on a screen you trust
```

In Backrest, choose **Add Repository** and paste them. Don't create backup plans in Backrest. Files restored from the UI land in `/srv/homeserver/restore`.

## 5. Pocket ID (optional single sign-on)

Pocket ID signs you in with passkeys, without passwords. It is installed only when `POCKET_ID_URL` is set.

1. Open `https://id.example.com/setup` and create your admin account with a passkey. Add a second passkey (e.g. your phone) under **Account → Passkeys** so losing one device doesn't lock you out.
2. Under **Administration → OIDC Clients → Add**, create `Komodo` with callback URL `https://komodo.example.com/auth/oidc/callback`. Copy the client ID and the client secret; the secret is shown only once.
3. On the server:
   ```bash
   sudo homeserver setup secrets   # KOMODO_OIDC_CLIENT_ID, KOMODO_OIDC_CLIENT_SECRET
   sudo homeserver apply           # turns Komodo's OIDC login on
   ```
4. Sign in to Komodo with the Pocket ID button. The first sign-in creates a Komodo user that is **disabled**. Log in once with the password admin, then enable that user (and make it an admin) under **Users**.
5. Optional: create a user group (e.g. `admins`), add yourself, and set it as **Allowed User Groups** on each OIDC client. An empty allowed group gives "You are not allowed to access this service".

Nexterm can use Pocket ID too: Nexterm's **Settings → Authentication** shows the callback URL to put in a second Pocket ID client. The issuer is `https://id.example.com`.
