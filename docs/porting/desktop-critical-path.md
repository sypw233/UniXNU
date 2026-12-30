# Peridot desktop test criteria

The December 23, 2026 plan investigated a `launchd` exit near
`init-exclavekit` after SystemCryptex and RAM Data had mounted. The following
kernel build also stopped at an `lck_mtx_init` call in the shared-region
patch. These findings describe the original investigation.

The plan required a recorded kernel and image, a live [Fastboot session](/porting/peridot-fastboot),
a temporary boot, an attributable BootLog showing progress through
`launchd`, `backboardd` and `SpringBoard`, and evidence of desktop interaction.
It kept Android and the persistent boot partitions unchanged. Root
authentication and user interaction require separate evidence.

For later test results, see [peridot on iOS 27](/porting/peridot-ios27).

[Full historical record in Chinese](/zh/porting/desktop-critical-path)
