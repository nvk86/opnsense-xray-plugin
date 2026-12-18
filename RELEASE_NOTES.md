# opnsense-xray-plugin 1.2.2

## Changes

- Select the GitHub Latest release of both Xray-core and HevSocks5Tunnel. Drafts, prereleases and snapshot tags are excluded.
- Stop before service interruption if the selected release lacks the required FreeBSD binaries, SHA256 metadata or Xray digest file. No fallback to a different build.
- Generate REALITY `password` in the running configuration and in GUI validation. Existing saved public keys and VLESS links continue to work.

## Upgrade

Run `sh install.sh` as root on OPNsense. Direct upgrades from 1.2.0 and 1.2.1 and reinstallation of 1.2.2 preserve saved settings. Clients running before installation restart during the upgrade, briefly interrupting traffic. Stopped clients remain stopped.

The installer replaces preview builds with the designated stable releases even if the displayed version is identical or newer. Check the proposed versions before confirming. After installation, verify the versions, test each client and confirm gateway status. No server changes or key rotation are required.
