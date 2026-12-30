# Peridot XNU entry tests

The initial D17AP MMU test used an Android v0 image containing peridot UEFI,
DarwinBoot, an arm64e DEVELOPMENT kernel and a 32 MiB FAT16 volume. It had
no Apple kernelcache extensions or root volume. Its checkpoints established
how far execution reached in that image.

Later fileset tests added reset protection, persistent logs and symbolization.
Match `entry.json`, the image and its kernel before interpreting an address
or comparing a watchdog interval. The original WSL helper assumed a single
source tree. The [current build instructions](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/docs/upstreaming.md)
use separate core, SoC and device repositories.

See [Fastboot evidence](/porting/peridot-fastboot) for the distinction
between a boot acknowledgement and kernel execution.

[Full historical record in Chinese](/zh/porting/peridot-entry)
