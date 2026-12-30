# Peridot diagnostic channels

The comparison considered UFS logging and rotating snapshots for persistent
evidence, USB CDC for live output, and firmware QR codes or screen grids for
early failures. These were design options. The [device test guide](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/docs/debugging-playbook.md)
describes the channels used by the peridot harness.

Use the persistent BootLog when it passes the baseline, boot ID, window
header and parser checks. Preserve all camera frames. When the log cannot
be attributed, try the complete frame grid if the entry metadata supports
it, then the cropped grid. Keep the reports separate. `evidence.json` records
the selected source and fallback reason. Successful decoding alone does
not establish boot progress.

[Full historical record in Chinese](/zh/porting/peridot-observability-research)
