"""Small readers for Avro and Parquet, written from their specifications and not from engine/src, to read what that wrote."""

import json
import struct


class Avro:
    """https://avro.apache.org/docs/1.12.0/specification/"""

    def __init__(self, raw):
        self.raw, self.at = raw, 0

    def take(self, n):
        self.at += n
        assert self.at <= len(self.raw), "The file ends too early."
        return self.raw[self.at - n:self.at]

    def long(self):
        n = shift = 0
        while True:
            byte = self.take(1)[0]
            n |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return (n >> 1) ^ -(n & 1)

    def value(self, kind):
        if isinstance(kind, list):
            return self.value(kind[self.long()])
        if isinstance(kind, dict):
            if kind["type"] != "record":
                raise AssertionError(kind)
            return {f["name"]: self.value(f["type"]) for f in kind["fields"]}
        return {"null": lambda: None, "int": self.long, "long": self.long, "string": lambda: self.take(self.long()).decode()}[kind]()

    def file(self):
        """The notes in its head, its schema and its records."""
        assert self.take(4) == b"Obj\x01"
        notes = {}
        while True:
            count = self.long()
            if not count:
                break
            for _ in range(count):
                key = self.take(self.long()).decode()
                notes[key] = self.take(self.long()).decode()
        mark, schema, out = self.take(16), json.loads(notes["avro.schema"]), []
        while self.at < len(self.raw):
            count, size = self.long(), self.long()
            end = self.at + size
            out += [self.value(schema) for _ in range(count)]
            assert self.at == end and self.take(16) == mark, "A block isn't as long as it says."
        return notes, schema, out


class Thrift:
    """The compact protocol: https://github.com/apache/thrift/blob/master/doc/specs/thrift-compact-protocol.md"""

    def __init__(self, raw):
        self.raw, self.at = raw, 0

    def byte(self):
        self.at += 1
        return self.raw[self.at - 1]

    def number(self):
        n = shift = 0
        while True:
            byte = self.byte()
            n |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return n

    def value(self, kind):
        if kind in (1, 2):
            return kind == 1
        if kind in (4, 5, 6):
            n = self.number()
            return (n >> 1) ^ -(n & 1)
        if kind == 8:
            n = self.number()
            self.at += n
            return self.raw[self.at - n:self.at]
        if kind == 9:
            head = self.byte()
            return [self.value(head & 15) for _ in range(self.number() if head >> 4 == 15 else head >> 4)]
        if kind == 12:
            out, last = {}, 0
            while True:
                head = self.byte()
                if not head:
                    return out
                last = last + (head >> 4) if head >> 4 else self.value(4)
                out[last] = self.value(head & 15)
        raise AssertionError(kind)


def parquet(raw):
    """The columns as [(name, number, values)], for files with plain values in one page for each column and group."""
    assert raw[:4] == raw[-4:] == b"PAR1"
    foot = Thrift(raw[-8 - struct.unpack("<I", raw[-8:-4])[0]:-8]).value(12)
    columns = [(s[4].decode(), s[9], s[1], []) for s in foot[2][1:]]
    for group in foot[4]:
        for (_, _, kind, out), chunk in zip(columns, group[1]):
            read = Thrift(raw)
            read.at = chunk[3][9]
            head = read.value(12)
            page = raw[read.at:read.at + head[3]]
            long, count = struct.unpack("<I", page[:4])[0], head[5][1]
            runs, there = Thrift(page[4:4 + long]), []
            while len(there) < count:
                n = runs.number()
                assert not n & 1, "Only runs are written."
                there += [runs.byte()] * (n >> 1)
            rest, at, held = page[4 + long:], 0, []
            for i in range(sum(there)):
                if kind == 0:
                    held.append(bool(rest[i // 8] >> i % 8 & 1))
                elif kind == 6:
                    n = struct.unpack("<I", rest[at:at + 4])[0]
                    held.append(rest[at + 4:at + 4 + n].decode())
                    at += 4 + n
                else:
                    form = {1: "<i", 2: "<q", 5: "<d"}[kind]
                    held.append(struct.unpack_from(form, rest, at)[0])
                    at += struct.calcsize(form)
            held = iter(held)
            out += [next(held) if t else None for t in there]
    assert all(len(c[3]) == foot[3] for c in columns)
    return [(name, number, values) for name, number, _, values in columns]
