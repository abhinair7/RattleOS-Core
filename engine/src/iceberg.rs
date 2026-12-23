//! Writes Apache Iceberg tables: https://iceberg.apache.org/spec/, version 2, with one Parquet file and one snapshot for each table.
//!
//! The lists of files are in Avro (https://avro.apache.org/docs/1.12.0/specification/), which is written here too. Iceberg keeps full
//! addresses inside its files, so whoever copies the folder to a store such as S3 names that address when exporting.

use crate::parquet;
use crate::sqlite::Cell;
use serde_json::{Value, json};
use std::path::Path;

#[derive(Default)]
struct Avro(Vec<u8>);

impl Avro {
    fn long(&mut self, n: i64) {
        let mut n = ((n << 1) ^ (n >> 63)) as u64;
        while n >= 0x80 {
            self.0.push(n as u8 | 0x80);
            n >>= 7;
        }
        self.0.push(n as u8);
    }

    fn text(&mut self, text: &str) {
        self.long(text.len() as i64);
        self.0.extend_from_slice(text.as_bytes());
    }

    /// A value of a type that may be empty, and isn't.
    fn some(&mut self, n: i64) {
        self.long(1);
        self.long(n);
    }

    /// The whole file: what its records look like, some notes, and the records in one block.
    fn file(schema: &Value, notes: &[(&str, String)], records: &[Avro], mark: &[u8; 16]) -> Vec<u8> {
        let mut out = Avro(b"Obj\x01".to_vec());
        out.long(notes.len() as i64 + 2);
        for (key, value) in [("avro.schema", schema.to_string()), ("avro.codec", "null".into())].iter().chain(notes) {
            out.text(key);
            out.text(value);
        }
        out.long(0);
        out.0.extend_from_slice(mark);
        out.long(records.len() as i64);
        out.long(records.iter().map(|r| r.0.len()).sum::<usize>() as i64);
        records.iter().for_each(|r| out.0.extend_from_slice(&r.0));
        out.0.extend_from_slice(mark);
        out.0
    }
}

fn field(id: u32, name: &str, kind: Value) -> Value {
    json!({"name": name, "type": kind, "field-id": id})
}

fn maybe(id: u32, name: &str) -> Value {
    json!({"name": name, "type": ["null", "long"], "default": null, "field-id": id})
}

fn random<const N: usize>() -> Result<[u8; N], String> {
    let mut bytes = [0u8; N];
    std::fs::File::open("/dev/urandom").and_then(|mut f| std::io::Read::read_exact(&mut f, &mut bytes)).map_err(|e| e.to_string())?;
    Ok(bytes)
}

fn uuid() -> Result<String, String> {
    let mut b: [u8; 16] = random()?;
    (b[6], b[8]) = (b[6] & 15 | 64, b[8] & 63 | 128);
    let hex: String = b.iter().map(|b| format!("{b:02x}")).collect();
    Ok(format!("{}-{}-{}-{}-{}", &hex[..8], &hex[8..12], &hex[12..16], &hex[16..20], &hex[20..]))
}

/// Write one table into an empty folder that will be found at `location`.
pub fn write(folder: &Path, location: &str, fields: &[parquet::Field], rows: &[Vec<Cell>]) -> Result<(), String> {
    let save = |name: &str, bytes: &[u8]| std::fs::write(folder.join(name), bytes).map_err(|e| format!("{name}: {e}"));
    for part in ["data", "metadata"] {
        std::fs::create_dir_all(folder.join(part)).map_err(|e| e.to_string())?;
    }
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_millis() as i64;
    let (id, mark) = (i64::from_be_bytes(random()?) >> 1 & i64::MAX >> 1 | 1, random::<16>()?);
    let kinds = |k: &str| match k { "yes" => "boolean", "date" => "date", "whole" => "long", "number" => "double", _ => "string" };
    let columns: Vec<Value> = fields.iter().enumerate().map(|(i, f)| json!({"id": i + 1, "name": f.name, "required": false, "type": kinds(&f.kind)})).collect();
    let schema = json!({"type": "struct", "schema-id": 0, "fields": columns});
    let mut held = json!({"format-version": 2, "table-uuid": uuid()?, "location": location, "last-sequence-number": 0, "last-updated-ms": now, "last-column-id": fields.len(),
        "current-schema-id": 0, "schemas": [schema], "default-spec-id": 0, "partition-specs": [{"spec-id": 0, "fields": []}], "last-partition-id": 999,
        "default-sort-order-id": 0, "sort-orders": [{"order-id": 0, "fields": []}], "properties": {"write.format.default": "parquet"}, "snapshots": [], "snapshot-log": [], "metadata-log": [], "refs": {}});
    if !rows.is_empty() {
        let data = format!("data/00000-0-{}.parquet", uuid()?);
        let bytes = parquet::write(fields, rows);
        save(&data, &bytes)?;

        let entry = json!({"type": "record", "name": "manifest_entry", "fields": [field(0, "status", json!("int")), maybe(1, "snapshot_id"), maybe(3, "sequence_number"), maybe(4, "file_sequence_number"),
            field(2, "data_file", json!({"type": "record", "name": "r2", "fields": [field(134, "content", json!("int")), field(100, "file_path", json!("string")), field(101, "file_format", json!("string")),
                field(102, "partition", json!({"type": "record", "name": "r102", "fields": []})), field(103, "record_count", json!("long")), field(104, "file_size_in_bytes", json!("long"))]}))]});
        let mut one = Avro::default();
        one.long(1); // Added
        one.some(id);
        one.some(1);
        one.some(1);
        one.long(0); // Rows, not deletions
        one.text(&format!("{location}/{data}"));
        one.text("PARQUET");
        one.long(rows.len() as i64);
        one.long(bytes.len() as i64);
        let manifest = format!("metadata/{}-m0.avro", uuid()?);
        let bytes = Avro::file(&entry, &[("schema", schema.to_string()), ("schema-id", "0".into()), ("partition-spec", "[]".into()), ("partition-spec-id", "0".into()), ("format-version", "2".into()), ("content", "data".into())], &[one], &mark);
        save(&manifest, &bytes)?;

        let list = json!({"type": "record", "name": "manifest_file", "fields": [field(500, "manifest_path", json!("string")), field(501, "manifest_length", json!("long")), field(502, "partition_spec_id", json!("int")),
            field(517, "content", json!("int")), field(515, "sequence_number", json!("long")), field(516, "min_sequence_number", json!("long")), field(503, "added_snapshot_id", json!("long")),
            field(504, "added_files_count", json!("int")), field(505, "existing_files_count", json!("int")), field(506, "deleted_files_count", json!("int")),
            field(512, "added_rows_count", json!("long")), field(513, "existing_rows_count", json!("long")), field(514, "deleted_rows_count", json!("long"))]});
        let mut one = Avro::default();
        one.text(&format!("{location}/{manifest}"));
        for n in [bytes.len() as i64, 0, 0, 1, 1, id, 1, 0, 0, rows.len() as i64, 0, 0] {
            one.long(n);
        }
        let name = format!("metadata/snap-{id}-1-{}.avro", uuid()?);
        save(&name, &Avro::file(&list, &[("snapshot-id", id.to_string()), ("parent-snapshot-id", "null".into()), ("sequence-number", "1".into()), ("format-version", "2".into())], &[one], &mark))?;

        let count = rows.len().to_string();
        held["last-sequence-number"] = json!(1);
        held["current-snapshot-id"] = json!(id);
        held["snapshots"] = json!([{"snapshot-id": id, "sequence-number": 1, "timestamp-ms": now, "schema-id": 0, "manifest-list": format!("{location}/{name}"),
            "summary": {"operation": "append", "added-data-files": "1", "added-records": count, "total-data-files": "1", "total-records": count}}]);
        held["snapshot-log"] = json!([{"timestamp-ms": now, "snapshot-id": id}]);
        held["refs"] = json!({"main": {"snapshot-id": id, "type": "branch"}});
    }
    save("metadata/v1.metadata.json", serde_json::to_string_pretty(&held).map_err(|e| e.to_string())?.as_bytes())?;
    save("metadata/version-hint.text", b"1")
}
