//! Cross-platform structural SWF symbol bridge for DopamineBH (Rust).
//!
//! Aligns reference Windows symbol/alias/version-name/recovered tables onto any same-patch
//! local SWF build across different obfuscator random seeds via deterministic ABC structure
//! and monotone DP alignment for OS-specific fields.

use serde_json::{Map, Value};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;

fn is_ffdec_prefix(s: &str) -> bool {
    matches!(
        s,
        "class" | "Class" | "method" | "var" | "const" | "package" | "namespace"
    )
}

pub fn is_ffdec_token(token: &str) -> bool {
    if let Some((prefix, tail)) = token.rsplit_once('_') {
        is_ffdec_prefix(prefix) && !tail.is_empty() && tail.bytes().all(|b| b.is_ascii_digit())
    } else {
        false
    }
}

fn ffdec_num(name: &str) -> Option<i64> {
    let (prefix, tail) = name.rsplit_once('_')?;
    if matches!(prefix, "class" | "method" | "var" | "const" | "package" | "namespace")
        && !tail.is_empty()
        && tail.bytes().all(|b| b.is_ascii_digit())
    {
        tail.parse().ok()
    } else {
        None
    }
}

pub fn translate_ffdec_token(token: &str, ref_to_local: &HashMap<String, String>) -> String {
    if let Some(rest) = token.strip_prefix("Class_") {
        let lower = format!("class_{rest}");
        if let Some(mapped) = ref_to_local.get(&lower) {
            if let Some(mrest) = mapped.strip_prefix("class_") {
                return format!("Class_{mrest}");
            }
            return mapped.clone();
        }
        return token.to_string();
    }
    ref_to_local
        .get(token)
        .cloned()
        .unwrap_or_else(|| token.to_string())
}

pub fn translate_ffdec_text(text: &str, ref_to_local: &HashMap<String, String>) -> String {
    translate_ffdec_text_with(text, |tok| translate_ffdec_token(tok, ref_to_local))
}

fn translate_ffdec_text_with<F: Fn(&str) -> String>(text: &str, f: F) -> String {
    let bytes = text.as_bytes();
    let is_word = |b: u8| b.is_ascii_alphanumeric() || b == b'_';
    let mut out = String::with_capacity(text.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if is_word(bytes[i]) {
            let start = i;
            while i < bytes.len() && is_word(bytes[i]) {
                i += 1;
            }
            let tok = &text[start..i];
            if is_ffdec_token(tok) {
                out.push_str(&f(tok));
            } else {
                out.push_str(tok);
            }
        } else {
            let ch = text[i..].chars().next().unwrap();
            out.push(ch);
            i += ch.len_utf8();
        }
    }
    out
}

fn val_str(v: &Value) -> &str {
    v.as_str().unwrap_or("")
}

fn val_i64(v: &Value) -> i64 {
    v.as_i64().unwrap_or(0)
}

fn main_block(data: &Value) -> Result<&Value, String> {
    let blocks = data
        .get("blocks")
        .and_then(|v| v.as_array())
        .filter(|b| !b.is_empty())
        .ok_or_else(|| "symbol map has no ABC blocks".to_string())?;
    blocks
        .iter()
        .max_by_key(|b| b.get("classes").and_then(|c| c.as_array()).map(|a| a.len()).unwrap_or(0))
        .ok_or_else(|| "symbol map has no ABC blocks".to_string())
}

fn align_unequal_span<'a>(ra: &[&'a [Value]], la: &[&'a [Value]]) -> Vec<(&'a [Value], &'a [Value])> {
    let (n, m) = (ra.len(), la.len());
    if n == 0 || m == 0 {
        return vec![];
    }
    let delta = n.abs_diff(m);
    if delta > 16 || n * m > 200_000 {
        return vec![];
    }
    let gap_cost: i64 = 64;
    let inf: i64 = 1_000_000_000;
    let mut dp = vec![vec![inf; m + 1]; n + 1];
    let mut bt = vec![vec![0u8; m + 1]; n + 1];
    for i in 0..=n {
        dp[i][0] = i as i64 * gap_cost;
        bt[i][0] = 2;
    }
    for j in 0..=m {
        dp[0][j] = j as i64 * gap_cost;
        bt[0][j] = 3;
    }
    bt[0][0] = 0;

    let r_nums: Vec<Option<i64>> = ra.iter().map(|x| x.get(4).and_then(|v| ffdec_num(val_str(v)))).collect();
    let l_nums: Vec<Option<i64>> = la.iter().map(|x| x.get(4).and_then(|v| ffdec_num(val_str(v)))).collect();

    for i in 1..=n {
        let rn = r_nums[i - 1];
        for j in 1..=m {
            let ln = l_nums[j - 1];
            let r_orig = ra[i - 1].get(3).map(val_str).unwrap_or("");
            let l_orig = la[j - 1].get(3).map(val_str).unwrap_or("");
            let mc = if r_orig == l_orig {
                0
            } else if let (Some(rv), Some(lv)) = (rn, ln) {
                let diff = (rv - lv).abs();
                if diff <= (delta as i64) + 4 { diff } else { 500 }
            } else {
                200
            };
            let mut best = dp[i - 1][j - 1] + mc;
            let mut op = 1u8;
            if dp[i - 1][j] + gap_cost < best {
                best = dp[i - 1][j] + gap_cost;
                op = 2;
            }
            if dp[i][j - 1] + gap_cost < best {
                best = dp[i][j - 1] + gap_cost;
                op = 3;
            }
            dp[i][j] = best;
            bt[i][j] = op;
        }
    }

    let mut pairs = Vec::new();
    let (mut i, mut j) = (n, m);
    while i > 0 && j > 0 {
        match bt[i][j] {
            1 => {
                pairs.push((ra[i - 1], la[j - 1]));
                i -= 1;
                j -= 1;
            }
            2 => i -= 1,
            _ => j -= 1,
        }
    }
    pairs.reverse();
    pairs
}

fn align_member_lists<'a>(ref_m: &[&'a [Value]], loc_m: &[&'a [Value]]) -> Vec<(&'a [Value], &'a [Value])> {
    let r_sig: Vec<(&str, &str)> = ref_m.iter().map(|m| (val_str(&m[0]), val_str(&m[2]))).collect();
    let l_sig: Vec<(&str, &str)> = loc_m.iter().map(|m| (val_str(&m[0]), val_str(&m[2]))).collect();
    if r_sig == l_sig {
        return ref_m.iter().copied().zip(loc_m.iter().copied()).collect();
    }

    let mut pairs = Vec::new();
    let mut keys: Vec<(&str, &str)> = Vec::new();
    for m in ref_m {
        let k = (val_str(&m[0]), val_str(&m[2]));
        if !keys.contains(&k) {
            keys.push(k);
        }
    }
    for k in keys {
        let ra: Vec<&[Value]> = ref_m.iter().copied().filter(|m| (val_str(&m[0]), val_str(&m[2])) == k).collect();
        let la: Vec<&[Value]> = loc_m.iter().copied().filter(|m| (val_str(&m[0]), val_str(&m[2])) == k).collect();
        if ra.len() == la.len() {
            pairs.extend(ra.into_iter().zip(la.into_iter()));
            continue;
        }
        let mut l_idx_by_name: HashMap<&str, usize> = HashMap::new();
        for (i, m) in la.iter().enumerate() {
            let name = val_str(&m[3]);
            if !name.starts_with("_-") {
                l_idx_by_name.insert(name, i);
            }
        }
        let mut matched: Vec<(usize, usize)> = Vec::new();
        for (i, m) in ra.iter().enumerate() {
            let name = val_str(&m[3]);
            if !name.starts_with("_-") {
                if let Some(&li) = l_idx_by_name.get(name) {
                    matched.push((i, li));
                }
            }
        }
        matched.push((ra.len(), la.len()));
        let (mut prev_r, mut prev_l) = (0usize, 0usize);
        for (ri, li) in matched {
            let r_span = &ra[prev_r..ri];
            let l_span = &la[prev_l..li];
            if r_span.len() == l_span.len() {
                pairs.extend(r_span.iter().copied().zip(l_span.iter().copied()));
            } else {
                pairs.extend(align_unequal_span(r_span, l_span));
            }
            if ri < ra.len() && li < la.len() {
                pairs.push((ra[ri], la[li]));
            }
            prev_r = ri + 1;
            prev_l = li + 1;
        }
    }
    pairs
}

pub struct StructuralMap {
    pub ref_to_local_ren: HashMap<String, String>,
    pub ref_to_local_orig: HashMap<String, String>,
    pub ref_cls_mem_to_local: HashMap<(String, String), String>,
}

pub fn build_structural_map(ref_sym: &Path, local_sym: &Path) -> Result<StructuralMap, String> {
    let ref_data: Value = serde_json::from_str(&fs::read_to_string(ref_sym).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let loc_data: Value = serde_json::from_str(&fs::read_to_string(local_sym).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;

    let rb = main_block(&ref_data)?;
    let lb = main_block(&loc_data)?;

    let mut r_classes: Vec<&[Value]> = rb
        .get("classes")
        .and_then(|v| v.as_array())
        .map(|a| a.iter().filter_map(|v| v.as_array().map(|x| x.as_slice())).collect())
        .unwrap_or_default();
    let mut l_classes: Vec<&[Value]> = lb
        .get("classes")
        .and_then(|v| v.as_array())
        .map(|a| a.iter().filter_map(|v| v.as_array().map(|x| x.as_slice())).collect())
        .unwrap_or_default();
    r_classes.sort_by_key(|c| val_i64(&c[0]));
    l_classes.sort_by_key(|c| val_i64(&c[0]));

    if r_classes.len() != l_classes.len() {
        return Err(format!(
            "Main ABC block class count differs: ref={} vs local={} (different game patch?)",
            r_classes.len(),
            l_classes.len()
        ));
    }

    let mut ref_to_local_ren = HashMap::new();
    let mut ref_to_local_orig = HashMap::new();
    let mut ref_cls_mem_to_local = HashMap::new();

    for (rc, lc) in r_classes.iter().zip(l_classes.iter()) {
        ref_to_local_ren.insert(val_str(&rc[2]).to_string(), val_str(&lc[2]).to_string());
        ref_to_local_orig.insert(val_str(&rc[1]).to_string(), val_str(&lc[1]).to_string());
    }

    let mut r_mem_by_owner: HashMap<i64, Vec<&[Value]>> = HashMap::new();
    if let Some(arr) = rb.get("members").and_then(|v| v.as_array()) {
        for m in arr {
            if let Some(ms) = m.as_array() {
                r_mem_by_owner.entry(val_i64(&ms[1])).or_default().push(ms.as_slice());
            }
        }
    }
    let mut l_mem_by_owner: HashMap<i64, Vec<&[Value]>> = HashMap::new();
    if let Some(arr) = lb.get("members").and_then(|v| v.as_array()) {
        for m in arr {
            if let Some(ms) = m.as_array() {
                l_mem_by_owner.entry(val_i64(&ms[1])).or_default().push(ms.as_slice());
            }
        }
    }

    for (rc, lc) in r_classes.iter().zip(l_classes.iter()) {
        let rm_list = r_mem_by_owner.get(&val_i64(&rc[0])).map(Vec::as_slice).unwrap_or(&[]);
        let lm_list = l_mem_by_owner.get(&val_i64(&lc[0])).map(Vec::as_slice).unwrap_or(&[]);
        for (rm, lm) in align_member_lists(rm_list, lm_list) {
            ref_cls_mem_to_local.insert(
                (val_str(&rc[2]).to_string(), val_str(&rm[4]).to_string()),
                val_str(&lm[4]).to_string(),
            );
            ref_to_local_ren.entry(val_str(&rm[4]).to_string()).or_insert_with(|| val_str(&lm[4]).to_string());
            ref_to_local_orig.entry(val_str(&rm[3]).to_string()).or_insert_with(|| val_str(&lm[3]).to_string());
        }
    }

    // Align methods
    if let (Some(r_meth), Some(l_meth)) = (
        rb.get("methods").and_then(|v| v.as_array()),
        lb.get("methods").and_then(|v| v.as_array()),
    ) {
        if r_meth.len() == l_meth.len() {
            for (rm, lm) in r_meth.iter().zip(l_meth.iter()) {
                if let (Some(rms), Some(lms)) = (rm.as_array(), lm.as_array()) {
                    if (val_str(&rms[1]), val_str(&rms[2]), val_i64(&rms[3]))
                        == (val_str(&lms[1]), val_str(&lms[2]), val_i64(&lms[3]))
                    {
                        let r5 = val_str(&rms[5]);
                        let l5 = val_str(&lms[5]);
                        if !r5.is_empty() && !l5.is_empty() {
                            ref_to_local_ren.entry(r5.to_string()).or_insert_with(|| l5.to_string());
                        }
                        let r4 = val_str(&rms[4]);
                        let l4 = val_str(&lms[4]);
                        if !r4.is_empty() && !l4.is_empty() {
                            ref_to_local_orig.entry(r4.to_string()).or_insert_with(|| l4.to_string());
                        }
                    }
                }
            }
        }
    }

    // Align namespaces
    if let (Some(r_ns), Some(l_ns)) = (
        rb.get("namespaces").and_then(|v| v.as_array()),
        lb.get("namespaces").and_then(|v| v.as_array()),
    ) {
        if r_ns.len() == l_ns.len() {
            for (rn, ln) in r_ns.iter().zip(l_ns.iter()) {
                if let (Some(rns), Some(lns)) = (rn.as_array(), ln.as_array()) {
                    let r2 = val_str(&rns[2]);
                    let l2 = val_str(&lns[2]);
                    if !r2.is_empty() && !l2.is_empty() {
                        ref_to_local_ren.entry(r2.to_string()).or_insert_with(|| l2.to_string());
                    }
                    let r1 = val_str(&rns[1]);
                    let l1 = val_str(&lns[1]);
                    if !r1.is_empty() && !l1.is_empty() {
                        ref_to_local_orig.entry(r1.to_string()).or_insert_with(|| l1.to_string());
                    }
                }
            }
        }
    }

    // Carry matching non-main blocks by identical class name
    let mut l_non_main_by_cls: HashMap<&str, &Value> = HashMap::new();
    if let Some(blocks) = loc_data.get("blocks").and_then(|v| v.as_array()) {
        for b in blocks {
            if std::ptr::eq(b, lb) { continue; }
            if let Some(classes) = b.get("classes").and_then(|v| v.as_array()) {
                for c in classes {
                    if let Some(cs) = c.as_array() {
                        l_non_main_by_cls.insert(val_str(&cs[1]), b);
                    }
                }
            }
        }
    }
    if let Some(blocks) = ref_data.get("blocks").and_then(|v| v.as_array()) {
        for b in blocks {
            if std::ptr::eq(b, rb) { continue; }
            if let Some(classes) = b.get("classes").and_then(|v| v.as_array()) {
                for c in classes {
                    if let Some(cs) = c.as_array() {
                        if let Some(&lb2) = l_non_main_by_cls.get(val_str(&cs[1])) {
                            let rc2: Vec<&[Value]> = b.get("classes").and_then(|v| v.as_array())
                                .map(|a| a.iter().filter_map(|x| x.as_array().map(|s| s.as_slice())).collect())
                                .unwrap_or_default();
                            let lc2: Vec<&[Value]> = lb2.get("classes").and_then(|v| v.as_array())
                                .map(|a| a.iter().filter_map(|x| x.as_array().map(|s| s.as_slice())).collect())
                                .unwrap_or_default();
                            for (rc, lc) in rc2.iter().zip(lc2.iter()) {
                                ref_to_local_ren.entry(val_str(&rc[2]).to_string()).or_insert_with(|| val_str(&lc[2]).to_string());
                            }
                            let rm2: Vec<&[Value]> = b.get("members").and_then(|v| v.as_array())
                                .map(|a| a.iter().filter_map(|x| x.as_array().map(|s| s.as_slice())).collect())
                                .unwrap_or_default();
                            let lm2: Vec<&[Value]> = lb2.get("members").and_then(|v| v.as_array())
                                .map(|a| a.iter().filter_map(|x| x.as_array().map(|s| s.as_slice())).collect())
                                .unwrap_or_default();
                            for (rm, lm) in align_member_lists(&rm2, &lm2) {
                                ref_to_local_ren.entry(val_str(&rm[4]).to_string()).or_insert_with(|| val_str(&lm[4]).to_string());
                            }
                        }
                    }
                }
            }
        }
    }

    Ok(StructuralMap {
        ref_to_local_ren,
        ref_to_local_orig,
        ref_cls_mem_to_local,
    })
}

pub fn build_ref_to_local(ref_sym: &Path, local_sym: &Path) -> Result<HashMap<String, String>, String> {
    Ok(build_structural_map(ref_sym, local_sym)?.ref_to_local_ren)
}

fn load_local_originals(local_sym: &Path) -> Result<(HashMap<String, String>, HashMap<(String, String), String>), String> {
    let data: Value = serde_json::from_str(&fs::read_to_string(local_sym).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let mut cls_orig = HashMap::new();
    let mut mem_orig = HashMap::new();
    if let Some(blocks) = data.get("blocks").and_then(|v| v.as_array()) {
        for b in blocks {
            let mut by_idx: HashMap<i64, String> = HashMap::new();
            if let Some(classes) = b.get("classes").and_then(|v| v.as_array()) {
                for c in classes {
                    if let Some(cs) = c.as_array() {
                        let ren = val_str(&cs[2]).to_string();
                        by_idx.insert(val_i64(&cs[0]), ren.clone());
                        cls_orig.insert(ren, val_str(&cs[1]).to_string());
                    }
                }
            }
            if let Some(members) = b.get("members").and_then(|v| v.as_array()) {
                for m in members {
                    if let Some(ms) = m.as_array() {
                        if let Some(owner) = by_idx.get(&val_i64(&ms[1])) {
                            mem_orig.insert((owner.clone(), val_str(&ms[4]).to_string()), val_str(&ms[3]).to_string());
                        }
                    }
                }
            }
        }
    }
    Ok((cls_orig, mem_orig))
}

pub fn bridge_aliases(
    ref_sym_path: &Path,
    ref_aliases_path: &Path,
    local_sym_path: &Path,
    local_version: &str,
    local_swf_strings: Option<&HashSet<String>>,
) -> Result<(Value, usize, usize), String> {
    let ref_data: Value = serde_json::from_str(&fs::read_to_string(ref_aliases_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let smap = build_structural_map(ref_sym_path, local_sym_path)?;
    let (loc_cls_orig, loc_mem_orig) = load_local_originals(local_sym_path)?;

    let mut bridged = Vec::new();
    let mut used_renamed = HashSet::new();
    let mut used_aliases = HashSet::new();
    let mut skipped = 0usize;

    if let Some(entries) = ref_data.get("aliases").and_then(|v| v.as_array()) {
        for entry in entries {
            let ref_renamed = entry.get("renamed").and_then(|v| v.as_str()).unwrap_or("");
            let alias = entry.get("alias").and_then(|v| v.as_str()).unwrap_or("");
            if ref_renamed.is_empty() || alias.is_empty() {
                skipped += 1;
                continue;
            }
            if let Some(strings) = local_swf_strings {
                if strings.contains(alias) {
                    skipped += 1;
                    continue;
                }
            }

            let (local_renamed, leaf, local_original) = if let Some((ref_cls, ref_mem)) = ref_renamed.split_once('.') {
                let Some(loc_cls) = smap.ref_to_local_ren.get(ref_cls) else {
                    skipped += 1;
                    continue;
                };
                let loc_mem = smap
                    .ref_cls_mem_to_local
                    .get(&(ref_cls.to_string(), ref_mem.to_string()))
                    .or_else(|| smap.ref_to_local_ren.get(ref_mem));
                let Some(loc_mem) = loc_mem else {
                    skipped += 1;
                    continue;
                };
                let cls_o = loc_cls_orig.get(loc_cls).map(String::as_str).unwrap_or(loc_cls);
                let mem_o = loc_mem_orig
                    .get(&(loc_cls.clone(), loc_mem.clone()))
                    .map(String::as_str)
                    .unwrap_or(loc_mem);
                (
                    format!("{loc_cls}.{loc_mem}"),
                    loc_mem.clone(),
                    format!("{cls_o}.{mem_o}"),
                )
            } else {
                let Some(loc_cls) = smap.ref_to_local_ren.get(ref_renamed) else {
                    skipped += 1;
                    continue;
                };
                let orig = loc_cls_orig.get(loc_cls).cloned().unwrap_or_else(|| loc_cls.clone());
                (loc_cls.clone(), loc_cls.clone(), orig)
            };

            if used_renamed.contains(&leaf) || used_aliases.contains(alias) {
                skipped += 1;
                continue;
            }
            used_renamed.insert(leaf);
            used_aliases.insert(alias.to_string());

            let mut new_entry = entry.as_object().cloned().unwrap_or_default();
            new_entry.insert("renamed".into(), Value::String(local_renamed));
            new_entry.insert("original".into(), Value::String(local_original));
            bridged.push(Value::Object(new_entry));
        }
    }

    let ok = bridged.len();
    let mut out = Map::new();
    out.insert(
        "schema_version".into(),
        ref_data.get("schema_version").cloned().unwrap_or(Value::from(1)),
    );
    out.insert("game_version".into(), Value::String(local_version.to_string()));
    out.insert("aliases".into(), Value::Array(bridged));
    Ok((Value::Object(out), ok, skipped))
}

pub fn bridge_version_names(
    ref_vnames_path: &Path,
    ref_to_local: &HashMap<String, String>,
    local_version: &str,
) -> Result<(Value, usize, usize), String> {
    let data: Value = serde_json::from_str(&fs::read_to_string(ref_vnames_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let mut carried = Map::new();
    let mut missing = data.get("missing").and_then(|v| v.as_object()).cloned().unwrap_or_default();
    let mut mapped_count = 0usize;
    let mut dropped_count = 0usize;

    if let Some(c) = data.get("carried").and_then(|v| v.as_object()) {
        for (old_name, ref_val) in c {
            let ref_name = ref_val.as_str().unwrap_or("");
            if is_ffdec_token(ref_name) {
                let local_name = translate_ffdec_token(ref_name, ref_to_local);
                let has_key = ref_to_local.contains_key(ref_name)
                    || ref_name
                        .strip_prefix("Class_")
                        .map(|r| ref_to_local.contains_key(&format!("class_{r}")))
                        .unwrap_or(false);
                if has_key {
                    carried.insert(old_name.clone(), Value::String(local_name));
                    mapped_count += 1;
                } else {
                    missing.insert(
                        old_name.clone(),
                        Value::String(format!("{ref_name} absent from {local_version}")),
                    );
                    dropped_count += 1;
                }
            } else {
                carried.insert(old_name.clone(), Value::String(ref_name.to_string()));
                mapped_count += 1;
            }
        }
    }

    let mut out = Map::new();
    out.insert("from".into(), data.get("from").cloned().unwrap_or(Value::String("10.11".into())));
    out.insert("to".into(), Value::String(local_version.to_string()));
    out.insert("carried".into(), Value::Object(carried));
    out.insert("missing".into(), Value::Object(missing));
    Ok((Value::Object(out), mapped_count, dropped_count))
}

pub fn bridge_recovered_edits(
    ref_recovered_path: &Path,
    ref_to_local: &HashMap<String, String>,
    local_aliases_data: &Value,
) -> Result<Value, String> {
    let ref_edits: Value = serde_json::from_str(&fs::read_to_string(ref_recovered_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let mut alias_by_leaf: HashMap<String, String> = HashMap::new();
    if let Some(aliases) = local_aliases_data.get("aliases").and_then(|v| v.as_array()) {
        for e in aliases {
            if let (Some(ren), Some(al)) = (
                e.get("renamed").and_then(|v| v.as_str()),
                e.get("alias").and_then(|v| v.as_str()),
            ) {
                let leaf = ren.rsplit('.').next().unwrap_or(ren);
                alias_by_leaf.insert(leaf.to_string(), al.to_string());
            }
        }
    }

    let map_sym = |name: &str| -> String {
        if is_ffdec_token(name) {
            let local = translate_ffdec_token(name, ref_to_local);
            alias_by_leaf.get(&local).cloned().unwrap_or(local)
        } else {
            name.to_string()
        }
    };

    let map_line = |text: &str| -> String {
        translate_ffdec_text_with(text, |tok| {
            let local = translate_ffdec_token(tok, ref_to_local);
            alias_by_leaf.get(&local).cloned().unwrap_or(local)
        })
    };

    let mut out = Map::new();
    if let Some(obj) = ref_edits.as_object() {
        for (_fname, edit) in obj {
            let Some(eobj) = edit.as_object() else { continue };
            let new_cls = map_sym(eobj.get("class").and_then(|v| v.as_str()).unwrap_or(""));
            let new_method = map_sym(eobj.get("method").and_then(|v| v.as_str()).unwrap_or(""));
            let new_lines: Vec<Value> = eobj
                .get("lines")
                .and_then(|v| v.as_array())
                .map(|arr| {
                    arr.iter()
                        .map(|item| match item.as_str() {
                            Some(s) => Value::String(map_line(s)),
                            None => item.clone(),
                        })
                        .collect()
                })
                .unwrap_or_default();
            let mut new_edit = eobj.clone();
            new_edit.insert("class".into(), Value::String(new_cls.clone()));
            new_edit.insert("method".into(), Value::String(new_method.clone()));
            new_edit.insert("lines".into(), Value::Array(new_lines));
            out.insert(format!("{new_cls}.{new_method}.as"), Value::Object(new_edit));
        }
    }
    Ok(Value::Object(out))
}
