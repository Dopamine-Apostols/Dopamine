use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    println!("cargo:rerun-if-env-changed=DOPAMINE_INSTALLER_PAYLOAD");
    let out_dir = PathBuf::from(env::var("OUT_DIR").expect("OUT_DIR"));
    let dest = out_dir.join("payload.rs");

    if let Ok(raw_path) = env::var("DOPAMINE_INSTALLER_PAYLOAD") {
        let p = PathBuf::from(raw_path.trim());
        if p.is_file() {
            let abs = fs::canonicalize(&p).unwrap_or(p);
            // Strip Windows verbatim prefix `\\?\` if present so include_bytes! stays cross-platform.
            let s = abs.to_string_lossy();
            let clean = s.strip_prefix(r"\\?\").unwrap_or(&s);
            println!("cargo:rerun-if-changed={clean}");
            let code = format!(
                "pub const PAYLOAD_EMBEDDED: bool = true;\npub static PAYLOAD_BYTES: &[u8] = include_bytes!({clean:?});\n"
            );
            fs::write(&dest, code).expect("write payload.rs");
            return;
        }
    }

    fs::write(
        &dest,
        "pub const PAYLOAD_EMBEDDED: bool = false;\npub static PAYLOAD_BYTES: &[u8] = &[];\n",
    )
    .expect("write placeholder payload.rs");
}
