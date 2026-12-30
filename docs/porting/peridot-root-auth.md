# Peridot system volume inputs

For iOS 27.0.1 `24A446`, `/chosen/system-volume-auth-blob` carries the
208-byte payload from the selected SystemVolume root-hash container.
The [board configuration](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/board.toml) supplies the base D17AP
values and a V57AP override.

| Donor | SystemVolume member | Payload SHA-256 |
| --- | --- | --- |
| D17AP | `Firmware/043-69323-664.dmg.aea.root_hash` | `aee231007968443effb4018000499430ecb1bba9a3f88cf7de6848ccbca5b148` |
| V57AP | `Firmware/043-70219-666.dmg.aea.root_hash` | `7e382d9ae6a4ceb4cf20826ec33e1a2ec3863ef30df2c7c9d25792de6cf2a2d4` |

SystemOS has a separate input. Verify the donor, length and digest before
packaging. This check establishes input identity only. Manifest delivery,
personalized verification, volume mounts and desktop startup require
independent evidence.

[Full historical record in Chinese](/zh/porting/peridot-root-auth)
