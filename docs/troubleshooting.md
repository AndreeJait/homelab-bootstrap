# Troubleshooting

Each of these problems was found on a real server; most are fixed in the scripts. Start with:

```bash
sudo homeserver status
homeserver logs provision
docker ps -a --format 'table {{.Names}}\t{{.Status}}'
docker logs <container> --tail 50
```

## Setup and network

| Symptom | Cause and fix |
| --- | --- |
| SSH drops in the middle of setup after changing the IP | Expected. Reconnect on the new address and run `sudo homeserver confirm-network`; it confirms the network and finishes the setup. If you don't, the old network comes back after 3 minutes. |
| `another homeserver command is running` | The error shows the process holding the lock. Follow it with `sudo tail -f /var/log/homeserver/provision.log`, or stop a stuck one with `sudo kill <pid>`. If the setup is waiting on the laptop's screen: `sudo systemctl stop homeserver-firstboot && sudo homeserver setup`. |
| `apply` can't pull | `/opt/homeserver` has no upstream branch. `apply` then uses the files as they are; copy new versions in with `rsync`. |
| The server switches itself off overnight | Check `journalctl -b -1 -u upower` and `upower -d`. If the charger reads "offline" and the battery capacity is low, upower powers off on purpose when the battery runs out. Fix the charger or cable, or replace the battery. |

## Docker and the tunnel

| Symptom | Cause and fix |
| --- | --- |
| Containers have no network after a reset or Docker problem | `sudo homeserver docker repair`. If that doesn't help: `sudo homeserver docker reinstall --force` (reboots; named volumes are lost, bind-mounted folders kept). |
| Image pulls fail with `mkdir /var/lib/containerd/…/ingest: no such file or directory` | containerd was still running when its folder was deleted. Run `sudo systemctl restart containerd docker`, then `sudo homeserver apply`. The reset now stops it first. |
| cloudflared: `failed to dial … 7844: i/o timeout`, and the pre-checks fail even for `api.cloudflare.com:443` | Containers have no internet; check with `docker run --rm --network homeserver curlimages/curl -sI https://api.cloudflare.com`. If `sudo iptables -t nat -S POSTROUTING` shows two MASQUERADE rules for `172.30.0.0/24` on different `br-…` bridges, an old network's bridge survived. Delete the bridge that isn't `br-<first 12 chars of docker network inspect homeserver -f '{{.Id}}'>` with `sudo ip link delete br-…`, delete its rule, then `sudo systemctl restart docker`. The reset now removes leftover bridges. |
| `WARNING: no successful backup in the last 36 hours` at login | Check `homeserver logs backup`. Usual causes: the USB disk unplugged, the Google login expired (the Google app is not published), or Docker down so the dumps failed. |
| `failed to sufficiently increase receive buffer size` | Harmless; QUIC is just a little slower. |
| A hostname shows nothing, `nslookup host 1.1.1.1` says `NXDOMAIN` | The DNS record is missing. Add a proxied CNAME `<sub>` → `<tunnel-id>.cfargotunnel.com`, and delete any old record with that name. |
| Error 502 | The tunnel can't reach the app: the container isn't running, or the hostname's URL is wrong. It must be the container name and port (e.g. `nexterm:6989`), never `localhost`. |
| Error 1033 | cloudflared isn't connected. Check its log for `Registered tunnel connection`. |

## Apps

| Symptom | Cause and fix |
| --- | --- |
| Komodo: server stays red, Periphery logs `Connection refused`, Core logs `komodo-ferretdb … name resolution` | FerretDB isn't running. If its log says `open /state/state.json: permission denied`, the folder is owned by root: run `sudo chown -R 1000:1000 /srv/homeserver/data/komodo/ferretdb-state`, then restart `komodo-ferretdb` and `komodo-core`. `apply` now creates the folder with the right owner. |
| Komodo + Pocket ID: `User registration is disabled` | An old Komodo setting blocked OIDC users. The current compose file allows OIDC users (they start disabled) and blocks password sign-up. Run `apply`, then enable the new user under **Users**. |
| Pocket ID: "You are not allowed to access this service" | The OIDC client has **Allowed User Groups** set and you aren't in any of them. Add yourself to the group, or clear the restriction. |
| Nexterm: `SSH authentication failed` | The server accepts keys only. Use an SSH-key identity whose public key is in `~/.ssh/authorized_keys` (see [apps.md](apps.md#3-nexterm)). `sudo journalctl -u ssh --since "10 min ago"` shows why a login was refused. |
| Komodo login: `You have N attempts remaining` | Rate limit: 5 attempts per 15 seconds. Wait a moment. |
