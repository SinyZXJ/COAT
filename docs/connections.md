# Connections

`coat start PROJECT_FOLDER` opens a private localhost owner workspace and a
separate guest listener. The host must stay running while invitations are used.
Drafts already saved in a contributor's browser survive a connection loss; the
host must become reachable again before delivery can finish.

## Different networks

1. Install and sign in to the official Tailscale client on the host.
2. Open COAT's **Share → Remote** connection.
3. If Tailscale requires first-time Funnel permission, follow the displayed
   Tailscale account link and enable it for this device.
4. Copy a collaborator's invitation from COAT. The recipient opens it in a browser.

On Linux, the Tailscale daemon may also require local operator permission. If
COAT reports this, the computer's administrator can run the following once:

```sh
sudo tailscale set --operator="$USER"
```

This lets that local user manage Tailscale. COAT displays the requirement and
waits for reconnection; it does not run sudo or change operator permissions.

COAT chooses an unused Funnel HTTPS port from 443, 8443 and 10000. It launches a
foreground `tailscale funnel` process directed at the guest listener. The owner's
localhost interface is never its target. On first use, Tailscale must finish provisioning its certificate and public DNS;
HTTPS can briefly be unavailable while this completes.

COAT stops its own process when sharing
stops or the host exits; it never calls a global `tailscale serve reset`.

Funnel URLs are internet reachable. An unguessable invitation grants access to
its selected context until expiry or revocation. Treat invitation links as
capabilities and send each only to its intended collaborator. Names are display
labels, not authenticated identities. Default invitation expiry is seven days.

Tailscale must support Funnel for the host's account and device. MagicDNS, HTTPS
and account policy requirements are handled by Tailscale, not duplicated in COAT.
Read the [official Funnel requirements](https://tailscale.com/kb/1223/funnel).
There is no COAT subscription or rented server requirement, but network service
availability and provider limits remain outside COAT's control.

## Same local network

Choose **Share → Local network**, or start with `--lan`. COAT detects an outbound
LAN address. On machines with several adapters, specify `--lan-url` using the
address reachable by collaborators. Their firewall/network must permit access
to the guest port (default 8766).

Plain HTTP supports all non-recording editors. It does not provide TLS and
browsers will not grant microphone access on an ordinary LAN HTTP address.
For audio, use Funnel or a trusted certificate matching your LAN hostname:

```sh
coat start PROJECT_FOLDER --lan --lan-url https://studio.example:8766 \
  --cert server.crt --key server.key
```

The certificate must already be trusted by the contributor's device. COAT does
not ask users to bypass browser certificate warnings. The simulation CA is
trusted only inside disposable participant containers and is never installed
into the developer's or user's browser trust store.

## Existing HTTPS infrastructure

**Share → Existing HTTPS address** supports a reverse proxy or tunnel already
configured to forward to the guest port. Preserve the public Host header.
Do not forward the owner port. Configure the origin in COAT so invitations and
same-origin validation match. This is an explicit advanced path, not an automatic
fallback to a different service.

## Files and recovery

Default state is stored in the platform's user data directory; `--data-dir`
overrides it. Keep the state directory and source files together when backing up.
A session copy may reference existing media beside the original project.

The current release has one host. It does not provide always-on cloud storage,
peer-to-peer database replication or automatic failover to another device.
