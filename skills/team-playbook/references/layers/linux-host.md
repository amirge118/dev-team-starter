# Layer: linux-host (systemd, firewall, proxy, VMs)

**Verify:** unit hardening, firewall default-deny and its allow rules, proxy allowlists, file ownership and modes, and that root-run tooling never follows paths a service user controls.

**Essential**
- `systemd-analyze verify <unit>`: unit syntax (inside the target OS).
- `systemd-analyze security <unit>`: hardening exposure score (inside the target OS).
- `nft -c -f <file>`: check an nftables ruleset without loading it (inside the target OS, needs root).
- `squid -k parse -f <file>`: Squid config parse, when a Squid proxy is used.

These run inside the guest or host they configure, so they are environment checks in `docs/TOOLING.md`, not `commands.*` on a developer laptop. On a production environment they need the user's approval, through the guard's `access_patterns`.

**Recommended**
- A rehearsal environment (clone or snapshot) where deploy scripts are tested before production.
- `lynis` for a host audit, on-demand.

**Pitfalls:** units with broad `ReadWritePaths`; `ProtectSystem=full` where `strict` fits; proxy domain ACLs that match reverse DNS of IP literals; deploy staging in predictable `/tmp` paths.
