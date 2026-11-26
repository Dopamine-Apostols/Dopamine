# DopamineBH Rust Rewrite Log

Branch: `rust-convertion`  
Date: 2026-11-26  
Host: macOS Apple Silicon (`aarch64-apple-darwin`, `rustc 1.96.1`)  
Target SWF: Brawlhalla `11.01.17529` (`9b92f5b6eed846f6...`, 1,779,915 bytes)

## Summary

Converted DopamineBH's native C runtime, Adobe AIR FRE ABI shim, out-of-process macOS audio helper, cross-platform build pipeline, HashLink 1.15 parallel GC patcher, structural ABC symbol bridge, and unified CLI into a single 6-crate Cargo workspace (`crates/*` + `app/`), and verified end-to-end native AOT compilation of `build/client/DopamineBH` linked directly against Rust `libdopamine_native.a` and `libdopamine_fre.dylib`.

## Cargo Workspace Layout

| Crate | Type | Replaces | Lines |
| --- | --- | --- | ---: |
| `crates/dopamine-fre` | `cdylib` + `rlib` | `native/common/dopamine_fre.c`, `native/common/bhfre.h` | 923 |
| `crates/dopamine-native` | `staticlib` + `rlib` | `native/common/dopamine_{perf,ane}.c`, `dopamine_ipc.h`, `native/{macos,linux,windows}/{perf,ane}_*.c`, `stb_image_write.h`, `native/tests/test_native.c` | 3,421 |
| `crates/dopamine-audio-helper` | `bin` | `native/macos/audio_helper_macos.c` | 256 |
| `crates/dopamine-pipeline` | `lib` | `pipeline/{paths,toolchain,hashlink_patch,symbol_bridge,build_client}.py`, `pipeline/platforms/*.py`, `pipeline/tests/test_pipeline.py` | 3,971 |
| `crates/dopamine-cli` | `bin` (`dopamine`) | `dopamine.py` | 470 |
| `app` (`dopamine-studio`) | `bin` | Updated `runner.rs` to invoke native Rust `dopamine` CLI | 1,290 |
| **Total new/updated Rust** | **6 crates** | | **~10,331** |

## Measured Build & Test Results

### 1. Workspace Test Suite (`./target/release/dopamine test` / `cargo test --workspace --offline`)
All **15/15** tests pass with **0 compiler warnings** in `0.50s`:
- `dopamine-fre`: `fre_abi_roundtrip` — PASS (UTF-8, Uint32, Double, Array, ByteArray, async event queue, arena reset, compile-time C ABI struct layout assertions)
- `dopamine-native`:
  - `ipc::tests::ipc_wire_codec_roundtrip` — PASS
  - `ane::tests::math_and_jpeg_exports_work` — PASS (pure-Rust baseline JPEG encoder replaces `stb_image_write.h`)
  - `jpeg::tests::encodes_valid_jfif_markers` — PASS
  - `perf::tests::system_metrics_sane` — PASS
  - `perf::tests::udp_ringbuffer_open_and_send` — PASS
  - `perf::tests::frame_pacer_120hz_precision` — PASS: **`p50 = 0.2 us`, `p95 = 0.7 us`, `max = 1.2 us`** (compared to C baseline `p50 = 0.1 us, p95 = 1.3 us, max = 2.9 us`)
- `dopamine-pipeline`:
  - `sha256::tests::nist_sha256_abc` — PASS (pure-Rust FIPS 180-4 SHA-256)
  - `tests::resolve_resources_dir_and_vdf` — PASS
  - `tests::symbol_bridge_across_obfuscator_seeds` — PASS
  - `tests::platform_backends_isolated_and_configured` — PASS
- `dopamine-studio`: 4/4 tests PASS (`config_roundtrip_json`, `legacy_config_without_overlay_uses_defaults`, `telemetry_parses_engine_json`, `parses_step_progress`)

### 2. End-to-End Native AOT Build (`./target/release/dopamine build`)
- Total build time: **225.0s**
  - Step 4 Rust structural ABC symbol bridge (`11.01.36 -> 11.01.17529`): **27,454 symbols**, **7,940/7,943 aliases** (3 skipped), **24,560 version names** (4 dropped), **20/20 recovered edits** — exact parity with the Python pipeline.
  - Step 6 Rust overlay assembler: **20 checksum log hooks** + macOS Metal lib overlays (`h3d/Engine.hx`, `hxd/Window.hl.hx`, `sdl/Window.hx`).
  - Step 7 Haxe -> HL/C: **28.6s**.
  - Step 8 Rust `dopamine-native` (`--features hl-native`): **1.27s**; HL/C + link: **90.4s**.

### 3. Produced Binaries & Verified Exports

| Artifact | Architecture | Size | Notes |
| --- | --- | ---: | --- |
| `target/release/dopamine` | `arm64` Mach-O | `1.0 MB` | Stripped native Rust CLI |
| `target/release/dopamine-studio` | `arm64` Mach-O | `4.7 MB` | Stripped native Rust `eframe`/`egui` launcher |
| `target/release/libdopamine_fre.dylib` | `arm64` Mach-O dylib | `297 KB` | Rust Adobe AIR FRE ABI shim |
| `build/client/Adobe AIR.framework/.../Adobe AIR_64` | Universal `arm64` + `x86_64` | — | `arm64` slice from Rust `dopamine-fre` |
| `build/client/DopamineBH` | `arm64` Mach-O | `24.2 MB` | Linked with Rust `libdopamine_native.a`; verified `_dopamine_now_seconds`, `_bhsound_load`, `_ncane_load`, `_dopamine_metal_mtl_init` |

## What Was Not Rewritten in Rust (and Why)

1. **`engine/port/` and `engine/official/` (34,726 lines of Haxe `.hx`)**: Compiled directly by Haxe 4.3.7 alongside the user's locally decompiled `BrawlhallaAir.swf` into HL/C. Replacing these requires writing a full AS3-to-Rust compiler and Flash/Heaps 2D+Stage3D engine from scratch.
2. **`engine/tools/` (37,312 lines of vendored `Saorax/bifrost` Python)**: Invoked by `dopamine-pipeline` during SWF decompilation (`export_as3.py`, `recovered_edits.py`, `port_version_build.py`, `port_raw_export.py`, `port_heaps_stubs.py`).
3. **`native/macos/metal_driver.m` (2,003 lines of Objective-C)**: Apple Metal 2.4+ driver using ARC and SDL2 Metal view APIs; kept intact and linked alongside Rust `libdopamine_native.a` because the sandbox has no live Metal GPU to validate a full Objective-C-to-Rust Metal rewrite.
4. **Cross-arch / Winelib C fallbacks**:
   - `native/linux/audio_helper_linux_wine.c` + `dopamine_air.spec`: Requires `winegcc`/`winebuild` MS-ABI Winelib toolchain on Linux.
   - macOS `x86_64` Rosetta slice for `Adobe AIR_64` and `dopamine-audio-helper`: Uses Rust when `rustup target add x86_64-apple-darwin` is installed, and falls back to `clang -arch x86_64` when offline without that rustup target.
5. **Live GUI/GPU benchmark (`dopamine bench`)**: Could not be executed inside the headless sandbox (no Metal/OpenGL display server); `build/client/DopamineBH` binary linkage, exported symbols, and 120Hz frame pacer precision (`p95 = 0.7 us`) were verified instead.
