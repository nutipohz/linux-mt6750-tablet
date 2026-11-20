# Optional retained-GPU physical LCD integration

The optional source in this repository combines retained-clock Panfrost rendering,
a separately named modular simpledrm display, and an owned Wayland session.
The legacy simple framebuffer remains available for early console and checked return.
The default build is unchanged: applying the optional patch/configuration is deliberate
hardware activation, not a harmless package update.

## Verified scope and limits

On the target tablet, the real native safety/render run exceeded 1,200 seconds with
more than 100 fresh samples. The matched battery-drain comparison passed the original
10% mean/median limits in both quiet windows, CPU-load matching, gauge-counter
cross-check, and temperature gates. Two actual reboot starts were automatic; the
intervening stop of the running screen completed checked console return before the
next automatic start. These are bounded results, not indefinite-stability evidence.

Rendering remains at a fixed retained operating point. No GPU DVFS, physical resource
release, or whole-system sleep is qualified. The shared touch supply is not toggled.
The battery repair acquires live sensor values and retains hot/cold/stale cut-offs;
normal-condition qualification is not calibration at environmental extremes.
Analogue playback and microphone capture remain disabled in the qualified deployment.

## Kernel source and configuration

Start from a fresh upstream `v7.3.1` tree and apply the normal tablet series through
its microSD/camera-I2C base patch (the pinned development base is
`976d4857a991174852ef3423262619723781d86e`). Do not apply the older experimental
Panfrost candidate on top: the new optional patch contains its qualified replacement.

```sh
git -C linux am "$PWD"/patches/linux/*.patch
# The public normal series already includes base patch 0033.

git -C linux apply --check "$PWD/patches/experimental/lcd/0001-qualified-render-and-display.patch"
git -C linux apply "$PWD/patches/experimental/lcd/0001-qualified-render-and-display.patch"
mkdir -p out-lcd
sh linux/scripts/kconfig/merge_config.sh -m -O "$PWD/out-lcd" \
  config/kernel-7.3.1.config config/kernel-lcd.fragment
make -C linux O="$PWD/out-lcd" ARCH=arm64 \
  CROSS_COMPILE=aarch64-linux-gnu- RUSTC=rustc olddefconfig
make -C linux O="$PWD/out-lcd" ARCH=arm64 \
  CROSS_COMPILE=aarch64-linux-gnu- -j2 \
  Image.gz modules mediatek/mt6750-k50v1-tablet.dtb
```

The fragment was resolved against the qualified sources and reproduced their complete
configuration byte-for-byte with the matching toolchain. Derived Rust probe metadata
requires Rust 1.97.1 / LLVM 22.1.6 even though Rust support is not enabled. Without that
compiler, those generated probe fields differ; do not pretend the exact configuration
hash still matches. Keep all kernel, device-tree, in-tree/external modules, and startup
admission guards from the same coherent build. Rebuild the separately maintained
connectivity/audio/camera modules; do not reuse a different release's module notes.
The commands build source artifacts, not a ready-to-flash recovery image.

## Display source and deployment templates

`tools/tablet-etc/` retains the input, rotation, ambient schedule, and artwork, with
`tablet_wayland.py` providing the optional presentation backend. Its GTK 3 layer-shell
path needs the corresponding GTK/GDK introspection libraries, Pycairo, the PyGObject
Cairo foreign bridge, and the standard `wlr-randr`/`wlopm` clients. Real draw/capture
acceptance is separate from successful imports.

`tools/display/templates/` contains the actual recovery, framebuffer transaction,
bootstrap, guardian, and unit source with operator-local values replaced by explicit
`@NAME@` tokens. Private rendering was compared byte-for-byte with the accepted
installation. This export adds no installable firmware, recovery-partition backup,
credentials, raw capture, device identity, or machine manifest. The portable bridge
uses the generic `/run/tablet-lcd` namespace; adapt its two path constants alongside
the rendered units when selecting another namespace.
`example-values.json` is deliberately synthetic test input, not deployment configuration.
Supply and verify local manifests, library/module hashes, original-file metadata,
partition identity, and recovery paths before any live use. Unresolved tokens must
never be accepted as hardware configuration.

The controller owns helper lifetimes. Only its seat/session helpers use
`DefaultDependencies=no`, so whole-manager shutdown cannot stop them before strict
invocation-checked return. The guardian retains ordinary shutdown ordering and
independent recovery bounds. Initial output power is synchronised with an already
blank panel, rather than waiting for another blank/wake event. Runtime traversal
uses the intended service umask while private records remain private.

## Source checks

On Linux with the existing Pillow/font dependencies:

```sh
python3 -B tools/display/tests/run.py
python3 -B -m unittest discover -s tools/tablet-etc -p 'test_*.py' -v
python3 -B tools/display/tests/run_fb_handover.py linux
cc -std=c11 -Wall -Wextra -Werror -O1 -g \
  -fsanitize=address,undefined -fno-omit-frame-pointer \
  linux/drivers/clk/mediatek/clk-mt6750-mfg-sequence-test.c -o out-lcd/mfg-test
out-lcd/mfg-test
```

The retained handover/owned-session tests keep all original scenarios and add a
positive initially blank/lit startup case. The C gate harness extracts the actual
production header/adapters; its pthread/parameter interfaces are explicitly host seams.
The larger private acceptance harness and operational evidence remain outside Git.
Unit/host checks do not themselves establish emitted LCD pixels, physical touch,
silent media routing, or recovery from an uninterruptible kernel operation.
