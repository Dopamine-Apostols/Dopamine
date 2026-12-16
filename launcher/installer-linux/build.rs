use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    println!("cargo:rerun-if-env-changed=DOPAMINE_INSTALLER_PAYLOAD");
    let out_dir = PathBuf::from(env::var("OUT_DIR").expect("OUT_DIR"));
    let generated = out_dir.join("payload.rs");

    if let Ok(payload_path) = env::var("DOPAMINE_INSTALLER_PAYLOAD") {
        let trimmed = payload_path.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            let canonical = fs::canonicalize(&p).unwrap_or_else(|e| {
                panic!(
                    "DOPAMINE_INSTALLER_PAYLOAD '{}' cannot be resolved: {e}",
                    p.display()
                )
            });
            println!("cargo:rerun-if-changed={}", canonical.display());
            let body = format!(
                "pub const PAYLOAD_EMBEDDED: bool = true;\npub const PAYLOAD_BYTES: &[u8] = include_bytes!(r#\"{}\"#);\n",
                canonical.display()
            );
            fs::write(&generated, body).expect("write payload.rs");
            return;
        }
    }

    // Placeholder so `cargo test --workspace` compiles cleanly on all OSes without a packed payload.
    let placeholder =
        "pub const PAYLOAD_EMBEDDED: bool = false;\npub const PAYLOAD_BYTES: &[u8] = &[];\n";
    fs::write(&generated, placeholder).expect("write placeholder payload.rs");
}
