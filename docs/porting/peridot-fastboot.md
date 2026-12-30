# Peridot Fastboot sessions and evidence

In the December 2026 WinUSB tests, enumeration sometimes succeeded while the
first product query stalled. One transfer completed its write and failed on
the response read. A pending reply can be mistaken for the next response.

The [device rules](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/AGENTS.md) require a claim on the standard
Fastboot interface and the exact reply `OKAYperidot` to `getvar:product`
on the same session. An incomplete or ambiguous reply ends the session.
The tests use only temporary `fastboot boot` and preserve all partitions.

Keep USB acknowledgement, entry execution, root mount and desktop progress
as separate results. Compare the persistent log with the pre-boot baseline
and verify its boot ID and parse checks. If attribution fails, evaluate
the [camera evidence separately](/porting/peridot-observability-research).

[Full historical record in Chinese](/zh/porting/peridot-fastboot)
