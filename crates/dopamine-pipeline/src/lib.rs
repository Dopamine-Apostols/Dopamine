//! DopamineBH Cross-Platform AOT Build Pipeline (Rust)

pub mod build_client;
pub mod hashlink_patch;
pub mod overlay;
pub mod paths;
pub mod platforms;
pub mod sha256;
pub mod symbol_bridge;
pub mod toolchain;

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::collections::HashSet;
    use std::fs;
    use std::path::PathBuf;

    fn temp_dir(tag: &str) -> PathBuf {
        let p = std::env::temp_dir().join(format!(
            "dopamine-test-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&p).unwrap();
        p
    }

    #[test]
    fn resolve_resources_dir_and_vdf() {
        let root = temp_dir("paths");
        let res = root.join("Brawlhalla.app/Contents/Resources");
        fs::create_dir_all(&res).unwrap();
        fs::write(res.join("BrawlhallaAir.swf"), b"FWS\x00\x00\x00\x00\x0011.01.17529").unwrap();

        let res_canon = fs::canonicalize(&res).unwrap();
        assert_eq!(paths::resolve_resources_dir(&root), Some(res_canon.clone()));
        assert_eq!(paths::resolve_resources_dir(&root.join("Brawlhalla.app")), Some(res_canon.clone()));
        assert_eq!(paths::resolve_resources_dir(&res), Some(res_canon));

        let info = paths::inspect_install(&root).expect("install");
        assert_eq!(info.platform_kind, "macos-app");
        assert_eq!(info.game_version, "11.01.17529");
        assert_eq!(info.swf_sha256.len(), 64);

        let vdf = root.join("libraryfolders.vdf");
        fs::write(&vdf, "\"libraryfolders\"\n{\n\t\"0\"\n\t{\n\t\t\"path\"\t\t\"/tmp/steamlib\"\n\t}\n}\n").unwrap();
        assert_eq!(paths::parse_libraryfolders_vdf(&vdf), vec![PathBuf::from("/tmp/steamlib")]);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn symbol_bridge_across_obfuscator_seeds() {
        let d = temp_dir("symbridge");
        let ref_sym = d.join("ref.json");
        let loc_sym = d.join("loc.json");

        let make_sym = |cls_orig: &str, cls_ren: &str, mem_orig: &str, mem_ren: &str, f_orig: &str, f_ren: &str| {
            json!({
                "blocks": [{
                    "index": 0,
                    "classes": [[1, cls_orig, cls_ren]],
                    "members": [
                        ["instance", 1, "method", mem_orig, mem_ren, "", 0],
                        ["instance", 1, "slot", f_orig, f_ren, "", 1]
                    ],
                    "methods": [[0, "method", "instance", 1, mem_orig, mem_ren, 0]],
                    "strings": [[10, f_orig, f_ren]],
                    "namespaces": []
                }]
            })
        };
        fs::write(&ref_sym, make_sym("_-WinCls", "class_10", "_-WinMem", "method_20", "_-WinVar", "var_30").to_string()).unwrap();
        fs::write(&loc_sym, make_sym("_-MacCls", "class_99", "_-MacMem", "method_88", "_-MacVar", "var_77").to_string()).unwrap();

        let r2l = symbol_bridge::build_ref_to_local(&ref_sym, &loc_sym).unwrap();
        assert_eq!(r2l.get("class_10").map(String::as_str), Some("class_99"));
        assert_eq!(r2l.get("method_20").map(String::as_str), Some("method_88"));
        assert_eq!(r2l.get("var_30").map(String::as_str), Some("var_77"));
        assert_eq!(
            symbol_bridge::translate_ffdec_text("Class_10.method_20(var_30)", &r2l),
            "Class_99.method_88(var_77)"
        );

        let ref_aliases = d.join("ref.aliases.json");
        fs::write(
            &ref_aliases,
            json!({
                "schema_version": 1,
                "game_version": "11.01.36",
                "aliases": [
                    {"renamed": "class_10", "original": "_-WinCls", "alias": "HeroMgr", "kind": "class"},
                    {"renamed": "class_10.method_20", "original": "_-WinCls._-WinMem", "alias": "tick", "kind": "method"}
                ]
            })
            .to_string(),
        )
        .unwrap();
        let empty = HashSet::new();
        let (bridged, ok, skip) = symbol_bridge::bridge_aliases(&ref_sym, &ref_aliases, &loc_sym, "11.01.17529", Some(&empty)).unwrap();
        assert_eq!((ok, skip), (2, 0));
        assert_eq!(bridged["aliases"][0]["renamed"], "class_99");
        assert_eq!(bridged["aliases"][0]["original"], "_-MacCls");
        assert_eq!(bridged["aliases"][1]["renamed"], "class_99.method_88");
        assert_eq!(bridged["aliases"][1]["original"], "_-MacCls._-MacMem");

        let ref_vnames = d.join("10.11_to_ref.json");
        fs::write(&ref_vnames, json!({"from": "10.11", "to": "11.01.36", "carried": {"class_1": "class_10", "class_2": "Entity"}, "missing": {}}).to_string()).unwrap();
        let (vn, mapped, dropped) = symbol_bridge::bridge_version_names(&ref_vnames, &r2l, "11.01.17529").unwrap();
        assert_eq!((mapped, dropped), (2, 0));
        assert_eq!(vn["carried"]["class_1"], "class_99");
        assert_eq!(vn["carried"]["class_2"], "Entity");

        let ref_rec = d.join("rec.json");
        fs::write(&ref_rec, json!({"class_10.method_20.as": {"class": "class_10", "method": "method_20", "lines": [["   ", 0], "   var x = var_30;"], "trailing_newline": true}}).to_string()).unwrap();
        let rec = symbol_bridge::bridge_recovered_edits(&ref_rec, &r2l, &bridged).unwrap();
        assert_eq!(rec["HeroMgr.tick.as"]["lines"][1], "   var x = var_77;");
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn platform_backends_isolated_and_configured() {
        let mac = platforms::get_platform("Darwin", "arm64");
        assert_eq!(mac.default_renderer(), "metal");
        assert_eq!(mac.default_audio_mode(), "async-helper");
        assert!(mac.hxml_extra_defines().contains(&"dopamine_metal"));
        assert!(mac.link_flags(std::path::Path::new("/tmp")).iter().any(|f| f == "Metal"));

        let mac_intel = platforms::get_platform("Darwin", "x86_64");
        assert_eq!(mac_intel.default_renderer(), "opengl");

        let lin = platforms::get_platform("Linux", "x86_64");
        assert_eq!(lin.default_renderer(), "opengl");
        assert_eq!(lin.default_audio_mode(), "async-helper");
        assert!(!lin.hxml_extra_defines().contains(&"dopamine_metal"));

        let win = platforms::get_platform("Windows", "AMD64");
        assert_eq!(win.default_renderer(), "dx11");
        assert_eq!(win.client_binary_name(), "DopamineBH.exe");
        assert_eq!(win.heaps_driver(), "dx");
    }
}
