//! Lakehouse loop. Same CSV path as the Python kit.
//!
//! Args: <repo-or-fixtures-root> [--counts]
//!
//! Host rustc build of the Rattle dialect program.

use std::collections::{BTreeMap, HashSet};
use std::collections::hash_map::DefaultHasher;
use std::env;
use std::fs;
use std::hash::{Hash, Hasher};
use std::io::Write;
use std::path::{Path, PathBuf};

#[derive(Clone)]
struct Row {
    shipment_id: String,
    hub: String,
    status: String,
    delay_hours: String,
    event_date: String,
}

struct QuarantineItem {
    line_number: i32,
    shipment_id: String,
    column: String,
    reason: String,
    source: String,
}

fn split_csv(line: &str) -> Vec<String> {
    line.split(',').map(|part| part.to_string()).collect()
}

fn read_lines(path: &Path) -> Vec<String> {
    let text = fs::read_to_string(path).unwrap_or_else(|_| {
        eprintln!("cannot open {}", path.display());
        std::process::exit(1);
    });
    text.lines()
        .map(|line| line.trim_end_matches('\r').to_string())
        .filter(|line| !line.is_empty())
        .collect()
}

fn json_string(text: &str, key: &str) -> String {
    let needle = format!("\"{key}\"");
    let Some(pos) = text.find(&needle) else {
        return String::new();
    };
    let rest = &text[pos + needle.len()..];
    let Some(colon) = rest.find(':') else {
        return String::new();
    };
    let rest = &rest[colon + 1..];
    let Some(start) = rest.find('"') else {
        return String::new();
    };
    let rest = &rest[start + 1..];
    let Some(end) = rest.find('"') else {
        return String::new();
    };
    rest[..end].to_string()
}

fn json_int(text: &str, key: &str) -> i32 {
    let needle = format!("\"{key}\"");
    let pos = text.find(&needle).unwrap_or(0);
    let rest = &text[pos..];
    let colon = rest.find(':').unwrap_or(0);
    rest[colon + 1..]
        .chars()
        .skip_while(|ch| ch.is_whitespace())
        .take_while(|ch| ch.is_ascii_digit() || *ch == '-')
        .collect::<String>()
        .parse()
        .unwrap_or(0)
}

fn parse_int(text: &str) -> Option<i32> {
    if text.is_empty() {
        return None;
    }
    text.parse::<i32>().ok()
}

fn parse_ymd(text: &str) -> Option<(i32, u32, u32)> {
    if text.len() != 10 || text.as_bytes()[4] != b'-' || text.as_bytes()[7] != b'-' {
        return None;
    }
    let y = parse_int(&text[0..4])?;
    let m = parse_int(&text[5..7])? as u32;
    let d = parse_int(&text[8..10])? as u32;
    if m < 1 || m > 12 || d < 1 || d > 31 {
        return None;
    }
    Some((y, m, d))
}

fn days_from_civil(y: i32, m: u32, d: u32) -> i32 {
    let y = y - if m <= 2 { 1 } else { 0 };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = (y - era * 400) as u32;
    let doy = (153 * (m + if m > 2 { 0 } else { 12 } - 3) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe as i32 - 719468
}

fn date_ord(text: &str) -> i32 {
    let (y, m, d) = parse_ymd(text).unwrap_or((1970, 1, 1));
    days_from_civil(y, m, d)
}

fn field(header: &[String], cols: &[String], name: &str) -> String {
    for (i, key) in header.iter().enumerate() {
        if key == name {
            return cols.get(i).map(|v| v.trim().to_string()).unwrap_or_default();
        }
    }
    String::new()
}

fn row_fault(header: &[String], cols: &[String], hubs: &HashSet<String>) -> Option<(String, String)> {
    let shipment_id = field(header, cols, "shipment_id");
    let hub = field(header, cols, "hub").to_uppercase();
    let status = field(header, cols, "status").to_lowercase();
    let delay_text = field(header, cols, "delay_hours");
    let event_date = field(header, cols, "event_date");

    if shipment_id.is_empty() {
        return Some(("shipment_id".into(), "required".into()));
    }
    if hub.is_empty() {
        return Some(("hub".into(), "required".into()));
    }
    if !hubs.contains(&hub) {
        return Some(("hub".into(), "unknown hub".into()));
    }
    if status.is_empty() {
        return Some(("status".into(), "required".into()));
    }
    if status != "in_transit" && status != "delayed" && status != "delivered" {
        return Some(("status".into(), "not a status".into()));
    }
    if event_date.is_empty() {
        return Some(("event_date".into(), "required".into()));
    }
    if parse_ymd(&event_date).is_none() {
        return Some(("event_date".into(), "not a date".into()));
    }
    if delay_text.is_empty() {
        return Some(("delay_hours".into(), "required".into()));
    }
    match parse_int(&delay_text) {
        None => return Some(("delay_hours".into(), "not an integer".into())),
        Some(delay) if delay < 0 => return Some(("delay_hours".into(), "negative".into())),
        Some(_) => {}
    }
    None
}

fn clean_row(header: &[String], cols: &[String]) -> Row {
    let delay = parse_int(&field(header, cols, "delay_hours")).unwrap_or(0);
    Row {
        shipment_id: field(header, cols, "shipment_id"),
        hub: field(header, cols, "hub").to_uppercase(),
        status: field(header, cols, "status").to_lowercase(),
        delay_hours: delay.to_string(),
        event_date: field(header, cols, "event_date"),
    }
}

fn split_rows(
    path: &Path,
    source: &str,
    hubs: &HashSet<String>,
    seen: &mut HashSet<String>,
    cleaned: &mut Vec<Row>,
    quarantined: &mut Vec<QuarantineItem>,
    landed: &mut i32,
) {
    if !path.is_file() {
        return;
    }
    let lines = read_lines(path);
    if lines.is_empty() {
        return;
    }
    let header = split_csv(&lines[0]);
    for (i, line) in lines.iter().enumerate().skip(1) {
        *landed += 1;
        let cols = split_csv(line);
        let shipment_id = field(&header, &cols, "shipment_id");
        let line_number = (i as i32) + 1;
        if let Some((column, reason)) = row_fault(&header, &cols, hubs) {
            quarantined.push(QuarantineItem {
                line_number,
                shipment_id,
                column,
                reason,
                source: source.to_string(),
            });
            continue;
        }
        let row = clean_row(&header, &cols);
        if seen.contains(&row.shipment_id) {
            quarantined.push(QuarantineItem {
                line_number,
                shipment_id: row.shipment_id,
                column: "shipment_id".into(),
                reason: "duplicate".into(),
                source: source.to_string(),
            });
            continue;
        }
        seen.insert(row.shipment_id.clone());
        cleaned.push(row);
    }
}

fn quarantine_fingerprint(item: &QuarantineItem) -> String {
    let key = format!(
        "{}|{}|{}|{}|{}",
        item.source, item.line_number, item.column, item.reason, item.shipment_id
    );
    let mut hasher = DefaultHasher::new();
    key.hash(&mut hasher);
    format!("{:08x}", (hasher.finish() & 0xffff_ffff) as u32)
}

fn data_rows(path: &Path) -> (Vec<String>, Vec<Vec<String>>) {
    if !path.is_file() {
        return (Vec::new(), Vec::new());
    }
    let lines = read_lines(path);
    if lines.is_empty() {
        return (Vec::new(), Vec::new());
    }
    let header = split_csv(&lines[0]);
    let rows: Vec<Vec<String>> = lines.iter().skip(1).map(|line| split_csv(line)).collect();
    (header, rows)
}

fn write_csv(path: &Path, header: &[&str], rows: &[Vec<String>]) {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).ok();
    }
    let mut out = fs::File::create(path).expect("write csv");
    let _ = writeln!(out, "{}", header.join(","));
    for row in rows {
        let _ = writeln!(out, "{}", row.join(","));
    }
}

fn resolve_layout(root: &Path) -> (PathBuf, PathBuf) {
    if root.join("fixtures").join("shipments.csv").is_file() {
        return (root.join("fixtures"), root.join(".demo-output"));
    }
    if root.join("shipments.csv").is_file() {
        let out = if root.file_name().and_then(|n| n.to_str()) == Some("fixtures") {
            root.parent().unwrap_or(root).join(".demo-output")
        } else {
            root.join(".demo-output")
        };
        return (root.to_path_buf(), out);
    }
    eprintln!("no shipments.csv under {}", root.display());
    std::process::exit(2);
}

fn row_csv(row: &Row) -> Vec<String> {
    vec![
        row.shipment_id.clone(),
        row.hub.clone(),
        row.status.clone(),
        row.delay_hours.clone(),
        row.event_date.clone(),
    ]
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        eprintln!("usage: lakehouse_loop <repo-or-fixtures-root> [--counts]");
        std::process::exit(2);
    }
    let counts_only = args.iter().any(|a| a == "--counts");
    let (fixtures, out) = resolve_layout(Path::new(&args[1]));

    let schema = fs::read_to_string(fixtures.join("schema.json")).unwrap_or_default();
    let mut table = json_string(&schema, "table");
    if table.is_empty() {
        table = "shipments".into();
    }
    let clock = fs::read_to_string(fixtures.join("clock.json")).unwrap_or_default();
    let as_of = json_string(&clock, "as_of");
    let stale_after = json_int(&clock, "stale_after_hours");
    let as_of_hour = if as_of.len() >= 13 {
        parse_int(&as_of[11..13]).unwrap_or(0)
    } else {
        0
    };
    let as_of_day = date_ord(&as_of[0..10.min(as_of.len())]);

    let mut hubs = HashSet::new();
    let hub_lines = read_lines(&fixtures.join("hubs.csv"));
    let hub_header = split_csv(&hub_lines[0]);
    for line in hub_lines.iter().skip(1) {
        let hub = field(&hub_header, &split_csv(line), "hub").to_uppercase();
        if !hub.is_empty() {
            hubs.insert(hub);
        }
    }

    let (mut raw_header, mut raw_landed) = data_rows(&fixtures.join("shipments.csv"));
    let (late_header, late_raw) = data_rows(&fixtures.join("late_arrivals.csv"));
    if raw_header.is_empty() && !late_header.is_empty() {
        raw_header = late_header;
    }
    raw_landed.extend(late_raw);

    let mut seen = HashSet::new();
    let mut cleaned = Vec::new();
    let mut quarantined = Vec::new();
    let mut landed = 0;
    split_rows(
        &fixtures.join("shipments.csv"),
        "shipments.csv",
        &hubs,
        &mut seen,
        &mut cleaned,
        &mut quarantined,
        &mut landed,
    );

    let mut newest = 0;
    let mut have_newest = false;
    for row in &cleaned {
        let ord = date_ord(&row.event_date);
        if !have_newest || ord > newest {
            newest = ord;
            have_newest = true;
        }
    }

    let mut late_clean = Vec::new();
    split_rows(
        &fixtures.join("late_arrivals.csv"),
        "late_arrivals.csv",
        &hubs,
        &mut seen,
        &mut late_clean,
        &mut quarantined,
        &mut landed,
    );

    let mut repairs = Vec::new();
    let mut late_current = Vec::new();
    for row in late_clean {
        if have_newest && date_ord(&row.event_date) < newest {
            repairs.push(row);
        } else {
            late_current.push(row);
        }
    }

    let mut table_rows = cleaned.clone();
    table_rows.extend(repairs.iter().cloned());
    table_rows.extend(late_current.iter().cloned());

    let mut delayed = Vec::new();
    for row in cleaned.iter().chain(late_current.iter()) {
        if row.status == "delayed" {
            delayed.push(row.clone());
        }
    }

    let mut groups: BTreeMap<(String, String), Vec<Row>> = BTreeMap::new();
    let mut actual: BTreeMap<(String, String), i32> = BTreeMap::new();
    for row in &table_rows {
        let key = (row.event_date.clone(), row.hub.clone());
        groups.entry(key.clone()).or_default().push(row.clone());
        *actual.entry(key).or_insert(0) += 1;
    }

    if out.exists() {
        fs::remove_dir_all(&out).ok();
    }
    let table_dir = out.join(&table);
    let mut part_bytes: BTreeMap<(String, String), u64> = BTreeMap::new();
    for (key, rows) in &groups {
        let part = table_dir
            .join(format!("event_date={}", key.0))
            .join(format!("hub={}", key.1))
            .join("part-000.csv");
        let csv_rows: Vec<Vec<String>> = rows.iter().map(row_csv).collect();
        write_csv(
            &part,
            &["shipment_id", "hub", "status", "delay_hours", "event_date"],
            &csv_rows,
        );
        part_bytes.insert(key.clone(), fs::metadata(&part).map(|m| m.len()).unwrap_or(0));
    }

    write_csv(
        &out.join("delayed.csv"),
        &["shipment_id", "hub", "status", "delay_hours", "event_date"],
        &delayed.iter().map(row_csv).collect::<Vec<_>>(),
    );

    let quarantine_csv: Vec<Vec<String>> = quarantined
        .iter()
        .map(|item| {
            vec![
                item.source.clone(),
                item.line_number.to_string(),
                item.shipment_id.clone(),
                item.column.clone(),
                item.reason.clone(),
                quarantine_fingerprint(item),
            ]
        })
        .collect();
    write_csv(
        &out.join("quarantine.csv"),
        &[
            "source",
            "line_number",
            "shipment_id",
            "column",
            "reason",
            "fingerprint",
        ],
        &quarantine_csv,
    );

    let schema_columns = [
        "shipment_id",
        "hub",
        "status",
        "delay_hours",
        "event_date",
    ];
    let landed_for_stats = raw_landed.len() as i32;
    let null_stats: Vec<Vec<String>> = schema_columns
        .iter()
        .map(|column| {
            let null_count = raw_landed
                .iter()
                .filter(|cols| field(&raw_header, cols, column).is_empty())
                .count() as i32;
            let rate = if landed_for_stats > 0 {
                100.0 * null_count as f64 / landed_for_stats as f64
            } else {
                0.0
            };
            vec![
                column.to_string(),
                landed_for_stats.to_string(),
                null_count.to_string(),
                format!("{rate:.1}"),
            ]
        })
        .collect();
    write_csv(
        &out.join("column_null_stats.csv"),
        &["column", "landed", "null_count", "null_rate_pct"],
        &null_stats,
    );

    let mut freshness = Vec::new();
    let mut stale_count = 0;
    for key in groups.keys() {
        let age = (as_of_day * 24 + as_of_hour) - (date_ord(&key.0) * 24);
        let stale = age > stale_after;
        if stale {
            stale_count += 1;
        }
        freshness.push(vec![
            key.0.clone(),
            key.1.clone(),
            age.to_string(),
            if stale { "yes".into() } else { "no".into() },
        ]);
    }
    write_csv(
        &out.join("freshness.csv"),
        &["event_date", "hub", "age_hours", "stale"],
        &freshness,
    );

    let mut breaks = Vec::new();
    let mut expected_keys = HashSet::new();
    let contract_lines = read_lines(&fixtures.join("partition_contract.csv"));
    let contract_header = split_csv(&contract_lines[0]);
    for line in contract_lines.iter().skip(1) {
        let cols = split_csv(line);
        let key = (
            field(&contract_header, &cols, "event_date"),
            field(&contract_header, &cols, "hub").to_uppercase(),
        );
        expected_keys.insert(key.clone());
        let expected_rows = parse_int(&field(&contract_header, &cols, "expected_rows")).unwrap_or(0);
        let got = *actual.get(&key).unwrap_or(&0);
        let reason = if !actual.contains_key(&key) {
            "missing partition"
        } else if got != expected_rows {
            "count mismatch"
        } else {
            continue;
        };
        breaks.push(vec![
            key.0,
            key.1,
            expected_rows.to_string(),
            got.to_string(),
            reason.to_string(),
        ]);
    }
    for (key, got) in &actual {
        if expected_keys.contains(key) {
            continue;
        }
        breaks.push(vec![
            key.0.clone(),
            key.1.clone(),
            String::new(),
            got.to_string(),
            "unexpected partition".into(),
        ]);
    }
    write_csv(
        &out.join("contract_breaks.csv"),
        &["event_date", "hub", "expected_rows", "actual_rows", "reason"],
        &breaks,
    );

    let mut bytes_by_hub: BTreeMap<String, u64> = BTreeMap::new();
    let mut counted: HashSet<(String, String)> = HashSet::new();
    for row in &table_rows {
        let key = (row.event_date.clone(), row.hub.clone());
        if counted.contains(&key) {
            continue;
        }
        counted.insert(key.clone());
        if let Some(size) = part_bytes.get(&key) {
            *bytes_by_hub.entry(row.hub.clone()).or_insert(0) += size;
        }
    }

    let counts_landed = landed;
    let counts_cleaned = table_rows.len() as i32;
    let counts_quarantined = quarantined.len() as i32;
    let counts_repaired = repairs.len() as i32;
    let counts_breaks = breaks.len() as i32;
    let counts_partitions = groups.len() as i32;
    let counts_delayed = delayed.len() as i32;

    let max_event = table_rows
        .iter()
        .map(|row| row.event_date.as_str())
        .max()
        .unwrap_or("");
    let watermark = format!(
        "{{\n  \"as_of\": \"{as_of}\",\n  \"max_event_date\": \"{max_event}\",\n  \"landed\": {counts_landed},\n  \"cleaned\": {counts_cleaned},\n  \"partitions\": {counts_partitions}\n}}\n"
    );
  let _ = fs::write(out.join("ingest_watermark.json"), watermark);
  let close_json = format!(
      "{{\n  \"landed\": {counts_landed},\n  \"cleaned\": {counts_cleaned},\n  \"quarantined\": {counts_quarantined},\n  \"repaired\": {counts_repaired},\n  \"stale_partitions\": {stale_count},\n  \"contract_breaks\": {counts_breaks},\n  \"ok\": {}\n}}\n",
      if counts_breaks > 0 { "false" } else { "true" }
  );
  let _ = fs::write(out.join("close.json"), close_json);

    let mut report = String::new();
    report.push_str("operator report\n");
    report.push_str(&format!("landed={counts_landed}\n"));
    report.push_str(&format!("dropped={}\n", counts_landed - counts_cleaned));
    report.push_str(&format!("cleaned={counts_cleaned}\n"));
    report.push_str(&format!("delayed={counts_delayed}\n"));
    report.push_str(&format!("quarantined={counts_quarantined}\n"));
    report.push_str(&format!("repaired={counts_repaired}\n"));
    report.push_str(&format!("stale_partitions={stale_count}\n"));
    report.push_str(&format!("contract_breaks={counts_breaks}\n"));
    report.push_str(&format!("partitions={counts_partitions}\n"));
    report.push_str(&format!("output={}\n", out.display()));
    report.push_str("column null rates:\n");
    let mut any_null = false;
    for row in &null_stats {
        if row[2] == "0" {
            continue;
        }
        any_null = true;
        report.push_str(&format!(
            "  column={} null_count={} null_rate_pct={}\n",
            row[0], row[2], row[3]
        ));
    }
    if !any_null {
        report.push_str("  none\n");
    }
    report.push_str("delayed shipments:\n");
    for row in &delayed {
        report.push_str(&format!(
            "  {} hub={} delay_hours={} date={}\n",
            row.shipment_id, row.hub, row.delay_hours, row.event_date
        ));
    }
    report.push_str("stale partitions:\n");
    for row in &freshness {
        if row[3] != "yes" {
            continue;
        }
        report.push_str(&format!(
            "  event_date={} hub={} age_hours={}\n",
            row[0], row[1], row[2]
        ));
    }
    report.push_str("contract breaks:\n");
    for row in &breaks {
        let expected = if row[2].is_empty() { "-" } else { &row[2] };
        report.push_str(&format!(
            "  event_date={} hub={} expected={} actual={} reason={}\n",
            row[0], row[1], expected, row[3], row[4]
        ));
    }
    report.push_str("quarantine:\n");
    for item in &quarantined {
        let id = if item.shipment_id.is_empty() {
            "-"
        } else {
            &item.shipment_id
        };
        report.push_str(&format!(
            "  source={} line={} id={} column={} reason={} fingerprint={}\n",
            item.source,
            item.line_number,
            id,
            item.column,
            item.reason,
            quarantine_fingerprint(item)
        ));
    }
    report.push_str("hub partition bytes:\n");
    for (hub, bytes) in &bytes_by_hub {
        report.push_str(&format!("  hub={hub} partition_bytes={bytes}\n"));
    }
    report.push_str(&format!(
        "close landed={counts_landed} cleaned={counts_cleaned} quarantined={counts_quarantined} repaired={counts_repaired} stale_partitions={stale_count} contract_breaks={counts_breaks}\n"
    ));

    fs::create_dir_all(&out).ok();
    fs::write(out.join("report.txt"), &report).ok();

    if counts_only {
        println!("landed\t{counts_landed}");
        println!("cleaned\t{counts_cleaned}");
        println!("quarantined\t{counts_quarantined}");
        println!("repaired\t{counts_repaired}");
        println!("stale_partitions\t{stale_count}");
        println!("contract_breaks\t{counts_breaks}");
        println!("partitions\t{counts_partitions}");
        println!("delayed\t{counts_delayed}");
    } else {
        print!("{report}");
    }
    if counts_breaks > 0 {
        std::process::exit(1);
    }
}
