# Changelog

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
