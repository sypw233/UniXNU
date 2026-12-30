# Redmi K90 graphics comparison for peridot

The original comparison covered Redmi K90 (`annibale`, SM8750, Adreno 830)
on iOS 26.6.2. Its user-space Metal frontend translates AIR to NIR and uses
Mesa ir3 to generate Adreno instructions for a separate kernel submission
path. The [device](https://github.com/iola1999/hackios-redmi-k90-annibale),
[kernel](https://github.com/iola1999/hackios-xnu-kernel) and
[user-space](https://github.com/iola1999/hackios-xnu-userland) repositories
document that platform.

The comparison separates compiler work from submission, memory mapping and
display integration. The reported timings apply to the K90. For Adreno 735
on SM8635, use the [peridot GPU test record](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/docs/device-tests/native-metal-v2-addon.md)
and its corresponding image versions.

[Full historical record in Chinese](/zh/porting/peridot-gpu-k90-reference)
