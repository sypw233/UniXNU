# SM8635 and peridot port comparisons

The December 23, 2026 survey reviewed same-board, same-SoC and related GPU
ports. It compared Darwin 26 ABI changes, Adreno 735 and NativeMetal V2
integration, display, touch, Data storage and other peripherals.

The Muyu and Uke ports provided graphics references. A shared GPU ID leaves
board power sequencing, SMMU streams and display routing to be checked
against the peridot device tree. The survey also separated RAM Data tests
from proposals for writable persistent storage. The cited projects retain
their own hardware results and revision histories.

Use the [peridot device record](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/porting.toml) for local evidence
and the [SoC branch](https://github.com/sypw233/UniXNU-sm8635-common/tree/xnu-43bit)
for the shared SM8635 implementation.

[Full historical record in Chinese](/zh/porting/peridot-sm8635-reference-findings)
