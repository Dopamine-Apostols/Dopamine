//! DopamineBH Native Runtime (Rust)
//!
//! Exports all `dopamine_*`, `bhsound_*`, and `ncane_*` C-ABI primitives linked directly
//! into the AOT-compiled `DopamineBH` HashLink/C binary.

pub mod ane;
pub mod ipc;
pub mod jpeg;
pub mod perf;
pub mod platform;
