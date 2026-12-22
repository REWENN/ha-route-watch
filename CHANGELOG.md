# Changelog

## 1.1.0

Route Watch checks whether new connections use the VPN tunnel selected for each service on your Keenetic or Netcraze router.

### What's new

- With automatic correction enabled, check active TCP and UDP connections on port 443 every 10 seconds. Independently verify an unexpected exit before making a change. Full checks still run every 15 minutes.
- Use **Разделять** to keep separate exits for two or more domains after DNS rotation. Route Watch can refresh a stale router entry when all affected pairs have been approved. A live IP shared across exits still needs a single route.
- Review per-domain measurements, DNS changes, observed failure intervals and verified recoveries in **Журнал**. Filter checks and export a CSV summary. The journal stays on the Home Assistant host and keeps up to 8,192 checks for up to 30 days.
- Reuse the existing Keenetic Router Pro session for checks and corrections. The journal controls now work in browsers that cannot iterate form controls.

### Installation and upgrade

Back up Home Assistant and the router. Update via HACS or extract the attached install ZIP into the Home Assistant configuration directory. Restart Home Assistant and reload the panel. The admin panel is in Russian. Setup is available in English and Russian.

Existing list settings and saved priorities are retained. **If automatic correction is already enabled, it can now act on the first independently verified mismatch.** Disable it before updating if you prefer to review the new behavior first. New installations start with automatic changes disabled.

Route Watch does not block packets or automatically enroll unknown domains. See the [setup and compatibility guide](https://github.com/REWENN/ha-route-watch/blob/v1.1.0/README.md).

## 1.0.2

First public release of Route Watch for Home Assistant.

- Match active router cache entries with current DNS results, including addresses still in use after a CDN rotation.
- Limit concurrent DNS requests to four. Retry missing answers and suspend automatic edits when the DNS snapshot is incomplete.
- Compare router DNS answers with the observed IPv4 egress of new HTTPS connections.
- Inspect domains, overlaps, automatic edits and recent checks in an admin-only sidebar panel.
- Remember which list wins a specific shared-domain or subnet conflict. Review or reset saved choices after DNS changes.
- Confirm repeated failures by hostname across rotating DNS answers. Revalidate each current address before making a change.
- Limit automatic edits to one per cycle, four addresses per hostname and 32 managed addresses in total. Verify the result and roll back unsuccessful additions.

### Upgrading from the private preview

The integration retains the three list settings. It starts a new sequence of failure observations for the updated repair logic. Refresh the panel after updating Home Assistant. For older YAML installations, follow the migration notes in the README.
