# Redmi Turbo 3 and POCO F6 on iOS 27

The early `peridot` tests used the D17AP ABI with SM8635 hardware. The
December 2026 logs cover XNU entry, UFS discovery and a read-only root with
volatile Data. The [device repository](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/README.en.md) now selects
`ios-27.0.1-24A446-v57ap`, the `iPhone18,3` donor with 16 KiB CPU pages.
The hardware device tree still describes peridot.

## Recorded milestones

- The December 28 baseline includes seven-core and eight-core runs, swipe
  unlock and Home Screen interaction. See the [desktop test criteria](/porting/desktop-critical-path).
- The December 29 V57AP M0 run (`20261229-151304-3731f750b8`) collected 141
  BootLog slots over 281 seconds. The log showed `launchd`, `backboardd` and
  `SpringBoard` alive, 4,948 zero-copy DPU flips and 4,965 GPU IBs with no
  GPU hangs or faults in that capture.

Keep the evidence for each image separate. The [device record](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/porting.toml)
identifies the tested builds. For source selection, see the
[companion repositories](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/docs/upstreaming.md).

## Related records

- [Temporary entry tests](/porting/peridot-entry) and [Fastboot evidence](/porting/peridot-fastboot)
- [System volume inputs](/porting/peridot-root-auth) and [diagnostic channels](/porting/peridot-observability-research)
- [SM8635 comparisons](/porting/peridot-sm8635-reference-findings) and [Redmi K90 graphics study](/porting/peridot-gpu-k90-reference)

[Full historical record in Chinese](/zh/porting/peridot-ios27)
