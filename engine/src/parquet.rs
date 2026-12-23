//! Writes Parquet: https://parquet.apache.org/docs/file-format/. Plain encoding, no compression, one page for each column in each group.

use crate::sqlite::Cell;

const GROUP: usize = 50_000;
const MAGIC: &[u8] = b"PAR1";

/// Thrift's compact protocol, which Parquet uses for everything but the values.
#[derive(Default)]
struct Thrift {
    out: Vec<u8>,
    last: Vec<i16>,
}

impl Thrift {
    fn number(&mut self, mut n: u64) {
        while n >= 0x80 {
            self.out.push(n as u8 | 0x80);
            n >>= 7;
        }
        self.out.push(n as u8);
    }
    fn signed(&mut self, n: i64) {
        self.number(((n << 1) ^ (n >> 63)) as u64);
    }
    fn field(&mut self, id: i16, kind: u8) {
        let last = self.last.last_mut().expect("a struct is open");
        self.out.push(((id - *last) as u8) << 4 | kind); // Every id here is within 15 of the one before.
        *last = id;
    }
    fn open(&mut self) {
        self.last.push(0);
    }
    fn close(&mut self) {
        self.out.push(0);
        self.last.pop();
    }
    fn i32(&mut self, id: i16, n: i64) {
        self.field(id, 5);
        self.signed(n);
    }
    fn i64(&mut self, id: i16, n: i64) {
        self.field(id, 6);
        self.signed(n);
    }
    fn bytes(&mut self, text: &str) {
        self.number(text.len() as u64);
        self.out.extend(text.as_bytes());
    }
    fn text(&mut self, id: i16, text: &str) {
        self.field(id, 8);
        self.bytes(text);
    }
    fn list(&mut self, id: i16, kind: u8, len: usize) {
        self.field(id, 9);
        if len < 15 {
            self.out.push((len as u8) << 4 | kind);
        } else {
            self.out.push(0xf0 | kind);
            self.number(len as u64);
        }
    }
}

pub struct Field {
    pub name: String,
    pub kind: String,
}

impl Field {
    /// Parquet's own number for the type of the stored values.
    fn stored(&self) -> i64 {
        match self.kind.as_str() {
            "yes" => 0,
            "date" => 1,
            "whole" => 2,
            "number" => 5,
            _ => 6,
        }
    }
}

struct Chunk {
    start: usize,
    size: usize,
    values: usize,
}

/// Which rows have a value, in the run-length form that Parquet calls definition levels.
fn levels(column: &[&Cell]) -> Vec<u8> {
    let mut runs = Thrift::default();
    let mut at = 0;
    while at < column.len() {
        let here = *column[at] != Cell::Null;
        let long = column[at..].iter().take_while(|c| (***c != Cell::Null) == here).count();
        runs.number((long as u64) << 1);
        runs.out.push(here.into());
        at += long;
    }
    let mut out = (runs.out.len() as u32).to_le_bytes().to_vec();
    out.extend(runs.out);
    out
}

fn values(field: &Field, column: &[&Cell]) -> Vec<u8> {
    let mut out = Vec::new();
    let held = column.iter().filter(|c| ***c != Cell::Null);
    if field.kind == "yes" {
        let bits: Vec<bool> = held.map(|c| matches!(c, Cell::Int(n) if *n != 0)).collect();
        return bits.chunks(8).map(|b| b.iter().enumerate().fold(0, |byte, (i, on)| byte | u8::from(*on) << i)).collect();
    }
    for cell in held {
        match (cell, field.kind.as_str()) {
            (Cell::Int(n), "number") => out.extend((*n as f64).to_le_bytes()),
            (Cell::Int(n), _) => out.extend(n.to_le_bytes()),
            (Cell::Real(n), _) => out.extend(n.to_le_bytes()),
            (Cell::Text(t), "date") => out.extend((crate::base::days(t).unwrap_or(0) as i32).to_le_bytes()),
            (Cell::Text(t), _) => {
                out.extend((t.len() as u32).to_le_bytes());
                out.extend(t.as_bytes());
            }
            (Cell::Null, _) => {}
        }
    }
    out
}

pub fn write(fields: &[Field], rows: &[Vec<Cell>]) -> Vec<u8> {
    let mut out = MAGIC.to_vec();
    let mut groups: Vec<(Vec<Chunk>, usize)> = Vec::new();
    for group in rows.chunks(GROUP) {
        let mut chunks = Vec::new();
        for (i, field) in fields.iter().enumerate() {
            let column: Vec<&Cell> = group.iter().map(|r| &r[i]).collect();
            let mut page = levels(&column);
            page.extend(values(field, &column));
            let mut head = Thrift::default();
            head.open();
            head.i32(1, 0); // A data page,
            head.i32(2, page.len() as i64); // with its size before
            head.i32(3, page.len() as i64); // and after compression, of which there is none.
            head.field(5, 12);
            head.open();
            head.i32(1, column.len() as i64);
            head.i32(2, 0);
            head.i32(3, 3);
            head.i32(4, 3);
            head.close();
            head.close();
            let start = out.len();
            out.extend(head.out);
            out.extend(page);
            chunks.push(Chunk { start, size: out.len() - start, values: column.len() });
        }
        groups.push((chunks, group.len()));
    }
    let mut foot = Thrift::default();
    foot.open();
    foot.i32(1, 1);
    foot.list(2, 12, fields.len() + 1);
    foot.open();
    foot.text(4, "rows");
    foot.i32(5, fields.len() as i64);
    foot.close();
    for (i, field) in fields.iter().enumerate() {
        foot.open();
        foot.i32(1, field.stored());
        foot.i32(3, 1); // May be empty.
        foot.text(4, &field.name);
        match field.stored() {
            6 => foot.i32(6, 0), // Text in UTF-8.
            1 => foot.i32(6, 6), // A date.
            _ => {}
        }
        foot.i32(9, i as i64 + 1); // Iceberg finds a column by its number.
        foot.close();
    }
    foot.i64(3, rows.len() as i64);
    foot.list(4, 12, groups.len());
    for (chunks, count) in &groups {
        foot.open();
        foot.list(1, 12, chunks.len());
        for (field, chunk) in fields.iter().zip(chunks) {
            foot.open();
            foot.i64(2, chunk.start as i64);
            foot.field(3, 12);
            foot.open();
            foot.i32(1, field.stored());
            foot.list(2, 5, 2);
            foot.signed(0);
            foot.signed(3);
            foot.list(3, 8, 1);
            foot.bytes(&field.name);
            foot.i32(4, 0);
            foot.i64(5, chunk.values as i64);
            foot.i64(6, chunk.size as i64);
            foot.i64(7, chunk.size as i64);
            foot.i64(9, chunk.start as i64);
            foot.close();
            foot.close();
        }
        foot.i64(2, chunks.iter().map(|c| c.size).sum::<usize>() as i64);
        foot.i64(3, *count as i64);
        foot.close();
    }
    foot.text(6, "RattleOS");
    foot.close();
    out.extend(&foot.out);
    out.extend((foot.out.len() as u32).to_le_bytes());
    out.extend(MAGIC);
    out
}
