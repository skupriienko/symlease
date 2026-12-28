#![forbid(unsafe_code)]

//! Zero-dependency Pure Safe Rust kernel for `symlease`.
//!
//! Implements deterministic iterative 3-color DFS over Cahill Serializable Snapshot
//! Isolation `rw-antidependency` edges (`reader -> writer`) and FNV-1a canonical
//! signature hashing over a JSON-over-stdio protocol.

use std::collections::{BTreeMap, BTreeSet};

/// Deterministic 64-bit FNV-1a hex fingerprint matching Python fallback.
pub fn fnv1a_hex(text: &str) -> String {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for &b in text.as_bytes() {
        hash ^= u64::from(b);
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    format!("{hash:016x}")
}

/// Detect directed cycles in Cahill `rw-antidependency` edge list via iterative 3-color DFS.
pub fn detect_rw_cycles(edges: &[(String, String)]) -> Vec<Vec<String>> {
    let mut nodes: BTreeSet<String> = BTreeSet::new();
    let mut adj: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for (src, dst) in edges {
        nodes.insert(src.clone());
        nodes.insert(dst.clone());
        adj.entry(src.clone()).or_default().push(dst.clone());
    }
    for neighbors in adj.values_mut() {
        neighbors.sort();
        neighbors.dedup();
    }

    let mut color: BTreeMap<String, u8> = nodes.iter().map(|n| (n.clone(), 0u8)).collect();
    let mut parent: BTreeMap<String, Option<String>> = BTreeMap::new();
    let mut cycles: Vec<Vec<String>> = Vec::new();

    for start in &nodes {
        if *color.get(start).unwrap_or(&0) != 0 {
            continue;
        }
        let mut stack: Vec<(String, usize)> = vec![(start.clone(), 0)];
        color.insert(start.clone(), 1);
        parent.insert(start.clone(), None);

        while let Some((u, idx)) = stack.last().cloned() {
            let neighbors_len = adj.get(&u).map_or(0, Vec::len);
            if idx < neighbors_len {
                if let Some(top) = stack.last_mut() {
                    top.1 = idx + 1;
                }
                let v = adj[&u][idx].clone();
                let v_color = *color.get(&v).unwrap_or(&0);
                if v_color == 0 {
                    color.insert(v.clone(), 1);
                    parent.insert(v.clone(), Some(u));
                    stack.push((v, 0));
                } else if v_color == 1 {
                    let mut path = vec![v.clone()];
                    let mut cur = Some(u.clone());
                    while let Some(c) = cur {
                        if c == v {
                            break;
                        }
                        path.push(c.clone());
                        cur = parent.get(&c).cloned().flatten();
                    }
                    path.push(v);
                    path.reverse();
                    if !cycles.contains(&path) {
                        cycles.push(path);
                    }
                }
            } else {
                color.insert(u, 2);
                stack.pop();
            }
        }
    }
    cycles
}

fn escape_json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn extract_json_string(raw: &str, key: &str) -> Option<String> {
    let needle = format!("\"{key}\"");
    let pos = raw.find(&needle)?;
    let rest = &raw[pos + needle.len()..];
    let colon = rest.find(':')?;
    let after_colon = rest[colon + 1..].trim_start();
    if !after_colon.starts_with('"') {
        return None;
    }
    let mut out = String::new();
    let mut chars = after_colon[1..].chars();
    while let Some(ch) = chars.next() {
        match ch {
            '"' => return Some(out),
            '\\' => match chars.next()? {
                '"' => out.push('"'),
                '\\' => out.push('\\'),
                'n' => out.push('\n'),
                'r' => out.push('\r'),
                't' => out.push('\t'),
                other => out.push(other),
            },
            other => out.push(other),
        }
    }
    None
}

/// Parse `"edges":[["a","b"],["b","a"]]` without external serde dependencies.
fn extract_edges(raw: &str) -> Vec<(String, String)> {
    let Some(pos) = raw.find("\"edges\"") else {
        return Vec::new();
    };
    let rest = &raw[pos + 7..];
    let Some(start_bracket) = rest.find('[') else {
        return Vec::new();
    };
    let slice = &rest[start_bracket..];
    let mut edges: Vec<(String, String)> = Vec::new();
    let mut depth = 0i32;
    let mut current_pair: Vec<String> = Vec::new();
    let mut in_str = false;
    let mut escaped = false;
    let mut buf = String::new();

    for ch in slice.chars() {
        if in_str {
            if escaped {
                buf.push(ch);
                escaped = false;
            } else if ch == '\\' {
                escaped = true;
            } else if ch == '"' {
                in_str = false;
                if depth == 2 {
                    current_pair.push(buf.clone());
                }
                buf.clear();
            } else {
                buf.push(ch);
            }
            continue;
        }
        match ch {
            '"' => {
                in_str = true;
                buf.clear();
            }
            '[' => {
                depth += 1;
                if depth == 2 {
                    current_pair.clear();
                }
            }
            ']' => {
                if depth == 2 && current_pair.len() >= 2 {
                    edges.push((current_pair[0].clone(), current_pair[1].clone()));
                }
                depth -= 1;
                if depth == 0 {
                    break;
                }
            }
            _ => {}
        }
    }
    edges
}

/// Dispatch one JSON request line and return one JSON response line.
pub fn handle_json_line(raw: &str) -> String {
    let op = extract_json_string(raw, "op").unwrap_or_default();
    match op.as_str() {
        "ping" => {
            "{\"ok\":true,\"worker\":\"symlease-worker\",\"version\":\"0.1.0\",\"unsafe\":false}"
                .to_string()
        }
        "hash_sig" => {
            let text = extract_json_string(raw, "text").unwrap_or_default();
            format!("{{\"ok\":true,\"fnv1a\":\"{}\"}}", fnv1a_hex(&text))
        }
        "detect_rw_cycles" => {
            let edges = extract_edges(raw);
            let cycles = detect_rw_cycles(&edges);
            let serialized_cycles: Vec<String> = cycles
                .iter()
                .map(|c| {
                    let items: Vec<String> = c.iter().map(|s| escape_json_str(s)).collect();
                    format!("[{}]", items.join(","))
                })
                .collect();
            format!(
                "{{\"ok\":true,\"has_cycle\":{},\"cycle_count\":{},\"edge_count\":{},\"cycles\":[{}]}}",
                !cycles.is_empty(),
                cycles.len(),
                edges.len(),
                serialized_cycles.join(",")
            )
        }
        _ => "{\"ok\":false,\"error\":\"UNKNOWN_OP\"}".to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_acyclic_single_rw_edge_allowed() {
        let edges = vec![("t1".to_string(), "t2".to_string())];
        assert!(detect_rw_cycles(&edges).is_empty());
    }

    #[test]
    fn test_cahill_ssi_cycle_detected() {
        let edges = vec![
            ("t1".to_string(), "t2".to_string()),
            ("t2".to_string(), "t1".to_string()),
        ];
        let cycles = detect_rw_cycles(&edges);
        assert_eq!(cycles.len(), 1);
        assert_eq!(cycles[0], vec!["t1", "t2", "t1"]);
    }

    #[test]
    fn test_json_dispatch() {
        let resp = handle_json_line("{\"op\":\"detect_rw_cycles\",\"edges\":[[\"a\",\"b\"],[\"b\",\"a\"]]}");
        assert!(resp.contains("\"has_cycle\":true"));
        assert!(handle_json_line("{\"op\":\"ping\"}").contains("\"symlease-worker\""));
    }
}
