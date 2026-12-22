<img src="custom_components/route_watch/brand/icon.png" width="88" alt="Route Watch">

# Route Watch for Home Assistant

**Find out which VPN tunnel your services actually use.** Route Watch compares DNS answers from your router with live connection records. It shows where traffic went, explains overlaps between routing lists, and can correct individual IPv4 routes on the first independently verified failure.

[Download the latest release](https://github.com/REWENN/ha-route-watch/releases/latest) · [Install with HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=REWENN&repository=ha-route-watch&category=integration) · [Changes](CHANGELOG.md) · [MIT license](LICENSE)

## Why we built it

We wanted AI services to use one VPN tunnel and Discord to use another. The router's domain lists looked right, yet new connections sometimes took the wrong exit. A CDN could rotate its addresses between checks. A broad network rule could capture an unrelated domain. Two services could also share a single IP.

Route Watch makes those cases visible from Home Assistant, even when your computer is off. Start with monitoring, check the evidence for each domain, then decide which lists the integration may edit.

![Route Watch panel using synthetic addresses](preview.png)

The admin panel is currently in Russian. The setup flow supports English and Russian. The [offline demo](demo.html) runs from a local checkout and uses example data.

## Features

- **Live routing checks.** With automatic correction enabled, scan the router’s TCP and UDP port 443 NAT records every 10 seconds. A suspected mismatch triggers a fresh DNS lookup and an independent TCP measurement for the affected names. Every 15 minutes, query the router for A records, open new TCP connections to public IPv4 addresses on port 443, and match the source and destination addresses and ports against the router's NAT table.
- **Admin dashboard.** Search by domain or IP, filter by list and status, inspect DNS changes and measured routes, export a CSV summary and run a read-only refresh.
- **Remembered priorities.** Choose which list wins a specific overlap. A decision follows the same pair of hostnames or the same hostname and subnet across IP changes. Active router cache entries count until their TTL expires. The Priorities tab also lists inactive decisions so you can remove them.
- **Opt-in corrections.** Enable each of three existing lists independently. Route Watch never creates lists, changes tunnel assignments or reorders your router rules.
- **Home Assistant alerts.** A summary sensor exposes the check time, domain count, egress totals and number of warnings. Persistent notifications flag repeated failures and conditions requiring review.
- **Optional Discord voice hints.** Inspect selected UDP flows from a computer on your LAN. The integration does not capture audio. NAT records alone cannot identify the application.

## Compatibility

This release targets one Keenetic or Netcraze router with compatible RCI, NDW4 authentication, three existing domain lists and two active WireGuard interfaces. It was tested with Home Assistant Core 2026.12.3, Keenetic Router Pro 2.2 and a Netcraze router. Other models and firmware versions may expose different API responses.

Install and configure [Keenetic Router Pro](https://github.com/cataseven/Keenetic-Router-Pro) first. Route Watch uses the selected integration’s active RCI client for discovery, checks and corrections. It does not initiate a new login for each poll. Session renewal is handled by Keenetic Router Pro and can still produce a normal sign-in notification. It requires local HTTP on port 80 at a private IPv4 address. Keep router management on a trusted LAN. The client interface is internal to Keenetic Router Pro and can change with updates. If it is unavailable, checks stop without opening a second session.

The three list roles are AI services, Discord and general VPN. You choose the actual lists. This version labels its two tunnel slots **SG** (Singapore) and **LV** (Latvia). These are configured labels, not country detection. Each list must have one active DNS routing rule pointing to a selected tunnel. Both tunnels must have distinct IPv4 addresses.

## Installation

Back up the router and Home Assistant first. New installations start with all automatic changes disabled.

### HACS custom repository

1. In HACS, open **Custom repositories** and add `https://github.com/REWENN/ha-route-watch` as an **Integration**.
2. Download **Route Watch** and restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → Route Watch** and select the configured router.
4. Map the three lists and both tunnels. Optionally enter the LAN IPv4 address of the computer used for Discord voice.
5. Open **Маршруты VPN** in the sidebar with an administrator account. Review the observed exits before enabling automatic changes.

### Manual installation

Download the install ZIP from [Releases](https://github.com/REWENN/ha-route-watch/releases/latest). Extract it into the Home Assistant configuration directory so the manifest is at `/config/custom_components/route_watch/manifest.json`. Restart Home Assistant and follow steps 3–5 above.

### Upgrading from 1.0.2

Route Watch retains your lists and priorities. **Automatic correction can now act on the first independently verified mismatch.** Turn it off before upgrading if you want to review the new behavior first. Restart Home Assistant after updating, then reload the panel. The journal imports the available history on the first check.

### Migrating from the old YAML monitor

Disable the old automatic switch. Review any pending operation and previously managed entries. Archive the old package and scripts outside their active locations, then restart Home Assistant. The integration blocks writes while it detects the previous YAML, switch or flag file. It does not claim ownership of old entries. If a restored switch remains, confirm the previous package is gone before removing its unavailable entity.

## How to use the panel

| Control | Purpose |
| --- | --- |
| Домены | Search all monitored domains and inspect individual addresses. |
| Отклонения | Review unexpected routes and conflicts. |
| Приоритеты | Select a winning list or use **Сбросить** to forget a decision. |
| Журнал | Filter scheduled, targeted and manual checks and export per-domain statistics. |
| Авто | Allow corrections and cleanup for the corresponding list. |
| Проверить сейчас | Refresh the live view without editing the router or advancing the scheduled failure counter. |

A single destination IP can use only one exit within the same routing policy. Choosing a winner affects every connection to that IP under that policy. It cannot split two applications sharing an address. A saved choice changes the expected exit for that overlap. If the current exit already matches, the conflict clears without a router edit. Otherwise Route Watch can attempt an exact address correction when the winning list has automatic changes enabled. Inconsistent or incomplete decisions across multiple overlaps block automatic correction.

### Keep separate exits

Choose **Разделять** for a pair of domains to retain the exit assigned to each list. The Priorities tab shows the expected and measured exits side by side, including after the overlap disappears. This option is also available for a previously saved pair. It does not change the global order of routing rules.

Selecting **Разделять** or pressing it again requests an immediate check of the chosen pair. When both lists allow corrections, this explicit action can refresh one verified stale entry without waiting for the next scan. It rechecks both DNS answers and exits. A one-minute limit prevents repeated manual edits. The regular refresh button stays read-only. A manual correction appears in the history and does not count as a scheduled failure.

Sometimes the router still matches an old IP after the two DNS answers have diverged. With automatic correction enabled for both lists, a single independently verified failure can trigger a targeted refresh of the stale member. The monitor requires two explicit domain entries, disjoint DNS answers, an expired cache record older than its original TTL plus one minute, and a confirmed wrong exit. It briefly removes and reinserts the same hostname, checks list membership and measures both destinations again. The intermediate configuration is never saved. A local snapshot and a pending-operation record support recovery after interruption.

A scan queries saved pairs first, then checks the remaining names in batches of four with a half-second pause between batches. This reduces pressure on filtered DNS resolvers with rate limits.

If both live answers still contain the same address, the monitor reports a conflict and does not force that IP onto either tunnel in this mode. You would need separate DNS answers or application-aware routing to split those connections.

### Multi-domain splits

When three or more names overlap, select **Разделять** for every pair with different exits. Several names using the same tunnel can share a live address. A missing decision, a conflicting priority, a live address shared across exits or incomplete measurements prevent a cache refresh. The monitor checks all participating names again after restoring one stale member. Groups larger than eight names wait for a full scan.

## Analytics and CSV export

Open **Журнал** in the admin panel to review scheduled, targeted and manual checks. Filter by time window, domain, IPv4 address or event type. Counts and frequent issues refer to entire matching checks. Expand an event to see DNS changes and expected and measured exits. The panel loads the journal on demand. Select **Показать** to refresh the results. The existing operational history is imported once as an archive with no inferred measurements.

The local SQLite database `analytics.db` keeps up to 8,192 checks for up to 30 days. It records measured destinations, issues and correction results. Passive connection scans and raw NAT tables are excluded. A shorter window may be available on busy networks. The archive is independent of the operational state used to decide whether a route can be changed.

Choose **Скачать CSV** for a per-domain summary of the matching checks. Duration counts only intervals between successive failures observed at most 20 minutes apart. A single failed check contributes zero seconds. A recovery after an action requires a measured deviation before the action and correct exits on all measured addresses of that name afterwards. The data cannot prove packet loss or the exact time an outage began.

## Fast checks

Route Watch monitors configured domains and selected service endpoints. It does not automatically add newly discovered domain names to your lists.

Route Watch samples connections through the existing Keenetic Router Pro client. It compares observed exits to known domain answers and checks the router’s DNS lists for new destinations. Unrelated traffic never becomes a probe target. The fast path only examines configured names and can refresh a stale binding for a saved split pair. Up to eight names are measured per batch. Repeated signals for the same host are throttled for a minute. A partial check cannot remove a managed exception or replace the full DNS history.

This is sampled detection. A short flow may disappear between scans. A busy scan skips a tick. The first packet may already have left, and existing connections can retain their old path. There is no packet blocking or DNS interception. Full checks still cover idle services. The dashboard’s regular refresh and the Windows checker stay read-only.

## How automatic correction works

1. A single automatic check can trigger a correction. A second measurement during the same check must confirm the same incorrect exit. The affected address can rotate. A plain DNS change with correct routing needs no action.
2. Recheck the current DNS answer, TLS certificate, NAT exit, active lists and tunnel addresses. Unknown exits, unreachable hosts, manual host routes, unapproved overlaps and unsaved router changes prevent an addition.
3. Add at most one exact IPv4 per cycle to an existing list. The limit is four managed addresses per hostname and 32 overall. Route Watch never removes a manual subnet to force an outcome.
4. Test a new connection. If the expected route fails, remove the attempted addition. A saved decision cannot guarantee that router firmware will honor a particular route.
5. Clean up only entries recorded as owned by Route Watch. Ordinary entries expire after at least 24 hours without being seen while DNS is working. A priority-specific entry can be withdrawn when its overlap disappears or the choice changes.

Disabling automatic changes pauses cleanup as well. Before uninstalling, review the list of managed IPs, clear any pending operation and reconcile those entries. Removing the integration does not automatically remove existing router entries.

## Diagnostics and privacy

Checks originate from the Home Assistant host. Per-device policies, browser DNS, IPv6, existing connections and application-specific behavior can produce different results. A list entry with no A record may be a parent for subdomains. The monitor checks listed hostnames and a small set of known service endpoints. It runs up to four DNS queries at once and retries missing answers. If a required or previously resolved hostname still has no public IPv4 address, the monitor pauses writes for that check.

The integration stores the last 256 scheduled reports and operational files under `/config/.storage/route_watch/<entry-id>/`. These files can contain domains, network addresses and router list snapshots. Do not post them publicly. For a bug report, include the integration version, Home Assistant version, router model, firmware and a redacted example of the unexpected route.

## Development

Use Python 3.12, Node.js and a checkout of this repository. The unit tests simulate Home Assistant and the router. Browser tests use local Chrome and synthetic data.

```sh
python -m pip install voluptuous playwright
python -B -m unittest discover -s tests -v
node --check custom_components/route_watch/panel.js
python -B tests/browser.py
python -B build.py
```

The build script packages an allowlist of component files and verifies every file in the ZIP. The demo, screenshots, tests and local state are excluded.
