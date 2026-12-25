"""Run the exact Smid MMLU parsers from two Git revisions. See README.md."""

import argparse
import hashlib
import json
import re
import struct
import subprocess
import tempfile
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
BASE = "df0580de25ea403976f50ae217e3003facbcb07e"
FIX = "718cc829dc2eac4dc619e9673ae382bb98c8a493"
SHORT = "fb16b96a78964ffa8a7dee1a2d0bf5b9cbb291e285645ad16237c269ad6fb978"
LONG = "9edfd3fe41baa48ba000831cc570e897bdb5ec13315deb6893cd32f2bb0d4061"
SUBJECTS = ["college_mathematics", "college_physics"]
DRIVER = r"""
use std::io::{self, Read};
fn main() {
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data).unwrap();
    let mut input = &data[..];
    while !input.is_empty() {
        let label = input[0];
        assert!(label < 4);
        let len = u32::from_le_bytes(input[1..5].try_into().unwrap()) as usize;
        let s = std::str::from_utf8(&input[5..5+len]).unwrap();
        let a = base::score_mmlu(s, label);
        let b = fix::score_mmlu(s, label);
        assert_eq!(a.expected, b.expected);
        println!("{}{}{}{}", a.predicted, b.predicted, a.correct as u8, b.correct as u8);
        input = &input[5+len..];
    }
}
"""


def module(name, revision):
    source = subprocess.check_output(
        ["git", "show", f"{revision}:crates/smid-eval/src/suites.rs"],
        cwd=ROOT,
        text=True,
    )
    result = source[
        source.index("pub struct MmluResult") : source.index(
            "/// Format an MMLU question"
        )
    ]
    functions = source[
        source.index("pub fn extract_answer") : source.index(
            "/// Built-in MMLU smoke test"
        )
    ]
    return f"mod {name} {{\n{result}{functions}\n}}\n"


def check(path, digest):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Unexpected input file {path}")


def compare(exe, rows):
    data = bytearray()
    for gold, text, _ in rows:
        assert gold in ("A", "B", "C", "D")
        encoded = text.encode()
        data.extend(struct.pack("<BI", ord(gold) - 65, len(encoded)))
        data.extend(encoded)
    output = subprocess.check_output([exe], input=data).decode("ascii").splitlines()
    for (gold, text, reference), (a, b, x, y) in zip(rows, output, strict=True):
        assert int(x) == (a == gold) and int(y) == (b == gold)
        yield a, b, gold, reference, text


def show(name, rows):
    c = sum(a != b for a, b, *_ in rows)
    up = sum(a != g == b for a, b, g, *_ in rows)
    down = sum(a == g != b for a, b, g, *_ in rows)

    def pair(j):
        return "/".join(str(sum(r[i] == r[j] for r in rows)) for i in (0, 1))

    missing = "/".join(str(sum(r[i] == "X" for r in rows)) for i in (0, 1))
    labels = sum(r[3] is not None for r in rows)
    print(
        name,
        len(rows),
        c,
        pair(2),
        up,
        down,
        missing,
        labels,
        pair(3) if labels else "-",
    )


def run(exe, folder):
    short = folder / "small.jsonl"
    long = folder / "hazy70.parquet"
    check(short, SHORT)
    check(long, LONG)
    brief = [
        ("ABCD"[row["answer"]], text, None)
        for row in map(json.loads, short.read_bytes().splitlines())
        for text in row["output"].values()
    ]
    assert len(brief) == 11236
    rows = pq.read_table(
        long,
        columns=[
            "subject",
            "answer",
            "choices",
            "instruction",
            "samples",
            "extracted_answers",
            "answer_correct",
        ],
        filters=[("subject", "in", SUBJECTS)],
    ).to_pylist()
    extended = []
    for row in rows:
        assert len(row["choices"]) == 4 and len(row["samples"]) == 100
        assert "step by step" in row["instruction"].lower()
        for text, label, ok in zip(
            row["samples"], row["extracted_answers"], row["answer_correct"], strict=True
        ):
            assert label in ("A", "B", "C", "D", None)
            assert (row["answer"] == label) == ok and len(text.split()) > 16
            extended.append((row["answer"], text, label))
    assert len(extended) == 20200
    short_results = list(compare(exe, brief))
    results = list(compare(exe, extended))
    print(
        "sample n changed gold_before/after gains losses unparsed_before/after labeled agreement_before/after"
    )
    show("short", short_results)
    show("single-A-D", [r for r in short_results if r[4] in ("A", "B", "C", "D")])
    show("long", results)
    show("first-per-question", results[::100])
    changed = [r for r in results if r[0] == "A" and r[1] != "A"]
    # Mirror the base standalone scan's ASCII boundaries. This identifies a token, not its meaning.
    first = re.compile(r"(?:^|[.\t\n\r\f ])([A-Da-d])(?=[.,)\t\n\r\f ]|$)")
    lower_a = [r for r in changed if (m := first.search(r[4].strip())) and m[1] == "a"]
    show("lower-a-to-BCD", [r for r in lower_a if r[1] in ("B", "C", "D")])
    missed = [r for r in lower_a if r[1] == "X"]
    show("lower-a-to-X", missed)
    boxed = re.compile(r"(?i)answer is\s*:?\s*\$?\\boxed\{[a-d]\}")
    show("with-boxed-marker", [r for r in missed if boxed.search(r[4])])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O to enable checks")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "compare.rs"
        src.write_text(module("base", BASE) + module("fix", FIX) + DRIVER)
        exe = Path(tmp) / "compare"
        subprocess.run(
            ["rustc", "--edition=2021", "-A", "dead_code", src, "-o", exe], check=True
        )
        run(exe, args.folder)
