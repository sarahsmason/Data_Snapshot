# DataSnapshot.py
# Python utility that summarizes the contents of a CSV file. Prompts for a file if none is given and returns:
#   - Per-column statistics (type, counts, unique values, numeric stats).
#   - Null and empty-string counts.
#   - Overall file metadata (row/column counts, rows with null/empty values).
# Two engines give identical results: pandas (if installed and allowed to load) and standard Python
# (no packages needed). By default the faster one for the file size is used.
# Author: Sarah Mason
# Date: 2026-01-04
# Updated: 2026-12-12


import argparse
import csv
import math
import os
import statistics
import sys
import time
from pathlib import Path

# Values treated as missing (null). Same list pandas uses by default, so both engines agree.
NA_TOKENS = frozenset([
    "", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND", "1.#QNAN",
    "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null",
])

# "auto" engine choice, from benchmarks: pandas is faster only on large, mostly-numeric files
# (about 30% faster at 30 MB). On smaller or text-heavy files standard Python is faster,
# partly because just loading pandas takes a second or so.
AUTO_PANDAS_MIN_BYTES = 10 * 1024 * 1024
AUTO_PANDAS_MIN_NUMERIC_SHARE = 0.7

FIELDS = [
    "column", "type", "non_null_count", "null_count", "empty_string_count", "null_or_empty_count",
    "unique", "mean", "median", "std", "min", "max",
]


class SnapshotError(Exception):
    """A problem with the input file, reported to the user without a traceback."""


# ---------------------------------------------------------------- input helpers
try:
    from prompt_toolkit import prompt as pt_prompt
    from prompt_toolkit.completion import PathCompleter
    _USE_PROMPT_TOOLKIT = True
except Exception:
    _USE_PROMPT_TOOLKIT = False


def _prompt_for_path(prompt_text):
    """Prompt for a path with tab completion when possible (prompt_toolkit, then readline)."""
    if _USE_PROMPT_TOOLKIT:
        return pt_prompt(prompt_text, completer=PathCompleter(expanduser=True))
    try:
        import glob
        import readline

        def _rl_completer(text, state):
            matches = glob.glob(os.path.expanduser(text) + "*")
            matches = [m + (os.sep if os.path.isdir(m) else "") for m in matches]
            return matches[state] if state < len(matches) else None

        readline.set_completer_delims(" \t\n;")
        readline.set_completer(_rl_completer)
        readline.parse_and_bind("tab: complete")
    except Exception:
        pass
    return input(prompt_text)


def clean_path(text):
    """Accept paths pasted from Windows 'Copy as path' (quoted) or dragged into a Mac terminal."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    if os.name != "nt":
        text = text.replace("\\ ", " ")
    return str(Path(text).expanduser())


def detect_encoding(path):
    """UTF-8 (with or without BOM) if it decodes, else Windows-1252 (common for files saved on Windows), else Latin-1."""
    with open(path, "rb") as f:
        sample = f.read(4 * 1024 * 1024)
    for enc in ("utf-8-sig", "cp1252"):
        try:
            sample.decode(enc)
            return enc
        except UnicodeDecodeError as e:
            # a multi-byte character cut off at the end of the sample is still valid UTF-8
            if enc == "utf-8-sig" and len(sample) == 4 * 1024 * 1024 and e.start >= len(sample) - 3:
                return enc
    return "latin-1"


# ---------------------------------------------------------------- shared helpers
def _mean_std(nums):
    """Mean and sample standard deviation, computed the same way by both engines."""
    n = len(nums)
    mean = math.fsum(nums) / n
    if n < 2:
        return mean, float("nan")
    return mean, math.sqrt(math.fsum((x - mean) * (x - mean) for x in nums) / (n - 1))


# ---------------------------------------------------------------- standard-Python engine
def summarize_python(path, encoding, nrows=None):
    with open(path, newline="", encoding=encoding) as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            raise SnapshotError("The file is empty.")
        ncols = len(header)
        values = [[] for _ in range(ncols)]
        nulls = [0] * ncols
        empties = [0] * ncols
        rows = rows_any = rows_all = 0
        na = NA_TOKENS
        for line_no, row in enumerate(reader, start=2):
            if nrows is not None and rows >= nrows:
                break
            if not row:
                continue  # blank line: pandas skips these too
            n = len(row)
            if n > ncols:
                raise SnapshotError(f"Line {line_no} has {n} fields but the header has {ncols}.")
            if n < ncols:
                row = row + [""] * (ncols - n)
            missing = 0
            for i, v in enumerate(row):
                if v in na:
                    nulls[i] += 1
                    missing += 1
                else:
                    s = v.strip()
                    if s:
                        values[i].append(s)
                    else:
                        empties[i] += 1
                        missing += 1
            rows += 1
            if missing:
                rows_any += 1
                if missing == ncols:
                    rows_all += 1

    records = []
    for i, name in enumerate(header):
        vals = values[i]
        rec = _base_record(name, rows, nulls[i], empties[i])
        kind, nums = _classify_python(vals)
        rec["type"] = kind
        if kind in ("integer", "decimal"):
            _numeric_stats(rec, kind, nums, len(set(nums)), statistics.median(nums), min(nums), max(nums))
        elif kind == "empty":
            rec["unique"] = 0
        else:
            distinct = set(vals)
            if _is_boolean(distinct):
                rec["type"] = "boolean"
            rec["unique"] = len(distinct)
        records.append(rec)
    return records, _meta(rows, len(header), rows_any, rows_all)


def _classify_python(vals):
    if not vals:
        return "empty", None
    try:
        nums = [float(v) for v in vals]
    except ValueError:
        nums = None
    # match pandas: no underscores ("1_000"), ASCII digits only, and "NAN"-style text is not a number
    if nums is not None and all(v.isascii() and "_" not in v for v in vals) and not any(x != x for x in nums):
        return ("integer" if all(x.is_integer() for x in nums) else "decimal"), nums
    return "text", None


def _is_boolean(distinct_values):
    """True/False columns, in any capitalisation. Only checked when there are few distinct values."""
    return len(distinct_values) <= 16 and {str(v).lower() for v in distinct_values} <= {"true", "false"}


def _numeric_stats(rec, kind, nums, unique, median, lo, hi, vectorized=False):
    rec["unique"] = unique
    if vectorized:  # numpy array: same formula, done in C (agrees with _mean_std to ~15 significant digits)
        n = len(nums)
        mean = math.fsum(nums) / n
        d = nums - mean
        rec["mean"] = mean
        rec["std"] = math.sqrt(float(d @ d) / (n - 1)) if n > 1 else float("nan")
    else:
        rec["mean"], rec["std"] = _mean_std(nums)
    rec["median"] = median
    rec["min"], rec["max"] = (int(lo), int(hi)) if kind == "integer" else (lo, hi)


# ---------------------------------------------------------------- pandas engine
def summarize_pandas(path, encoding, nrows=None):
    import numpy as np
    import pandas as pd

    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, na_filter=False,
                         encoding=encoding, nrows=nrows)
    except pd.errors.EmptyDataError:
        raise SnapshotError("The file is empty.")
    except pd.errors.ParserError as e:
        import re
        m = re.search(r"Expected (\d+) fields in line (\d+), saw (\d+)", str(e))
        if m:
            raise SnapshotError(f"Line {m.group(2)} has {m.group(3)} fields but the header has {m.group(1)}.")
        raise SnapshotError(f"The file isn't a regular CSV: {e}")

    na_list = list(NA_TOKENS)
    rows = len(df)
    missing_any = None
    missing_count = None
    records = []
    for name in df.columns:
        raw = df[name].fillna("")  # short rows come back as missing
        null_mask = raw.isin(na_list)
        present = raw[~null_mask]

        # Quick look at a sample: a clear text column skips the (slow) full number parse.
        sample = present.head(2000)
        sample_bad = sample[pd.to_numeric(sample, errors="coerce").isna()]
        looks_text = bool(len(sample_bad)) and bool(sample_bad.str.strip().ne("").any())

        if looks_text:
            nums, parsed = None, None
            unparsed = ~null_mask
        else:
            nums = pd.to_numeric(raw.mask(null_mask), errors="coerce")
            parsed = nums.notna()
            unparsed = ~null_mask & ~parsed

        # Whitespace-only cells, found by checking each distinct value once rather than every cell
        if unparsed.any():
            distinct = pd.Series(raw[unparsed].unique())
            blanks = distinct[distinct.str.strip().eq("")]
            empty_mask = raw.isin(blanks) if len(blanks) else pd.Series(False, index=raw.index)
        else:
            empty_mask = unparsed  # all False
        miss = null_mask | empty_mask
        missing_count = miss.astype("int32") if missing_count is None else missing_count + miss
        n_text = int(unparsed.sum() - empty_mask.sum())

        rec = _base_record(name, rows, int(null_mask.sum()), int(empty_mask.sum()))
        if n_text == 0 and parsed is not None and parsed.any():
            values = nums[parsed].astype("float64")
            arr = values.to_numpy()
            kind = "integer" if bool(np.all(np.isfinite(arr) & (arr == np.floor(arr)))) else "decimal"
            rec["type"] = kind
            _numeric_stats(rec, kind, arr, int(values.nunique()), float(values.median()),
                           float(arr.min()), float(arr.max()), vectorized=True)
        elif n_text == 0:
            rec["type"] = "empty"
            rec["unique"] = 0
        else:
            # trim each distinct value once rather than every cell
            distinct = pd.Series(raw[~miss].unique()).str.strip().unique()
            rec["type"] = "boolean" if _is_boolean(distinct) else "text"
            rec["unique"] = int(len(distinct))
        records.append(rec)

    if missing_count is None:
        rows_any = rows_all = 0
    else:
        rows_any = int((missing_count > 0).sum())
        rows_all = int((missing_count == len(df.columns)).sum())
    return records, _meta(rows, len(df.columns), rows_any, rows_all)


# ---------------------------------------------------------------- records & output
def _base_record(name, rows, nulls, empties):
    rec = {f: None for f in FIELDS}
    rec.update(column=name, non_null_count=rows - nulls, null_count=nulls,
               empty_string_count=empties, null_or_empty_count=nulls + empties)
    return rec


def _meta(rows, cols, rows_any, rows_all):
    return {"total_rows": rows, "total_columns": cols,
            "rows_with_any_null_or_empty": rows_any, "rows_with_all_null_or_empty": rows_all}


def _fmt(v, width=None):
    if v is None:
        s = ""
    elif isinstance(v, float):
        s = "" if math.isnan(v) else (f"{v:,.0f}" if v.is_integer() and abs(v) < 1e15 else f"{v:,.4g}" if abs(v) >= 1e6 else f"{v:,.4f}".rstrip("0").rstrip("."))
    elif isinstance(v, int):
        s = f"{v:,}"
    else:
        s = str(v)
    if width and len(s) > width:
        s = s[: width - 1] + "…"
    return s


def _print_table(headers, rows, numeric_cols=()):
    cells = [[_fmt(r.get(h), 28) for h in headers] for r in rows]
    widths = [max(len(h), *(len(c[i]) for c in cells)) if cells else len(h) for i, h in enumerate(headers)]
    def line(vals):
        return "  ".join(v.rjust(w) if h in numeric_cols else v.ljust(w) for v, w, h in zip(vals, widths, headers)).rstrip()
    print(line(headers))
    print("  ".join("-" * w for w in widths))
    for c in cells:
        print(line(c))


def print_report(path, records, meta, engine, encoding, seconds, nrows):
    print(f"\n=== File summary: {os.path.basename(path)} ===")
    if nrows is not None:
        print(f"(first {nrows:,} rows only)")
    print(f"Total rows:                 {meta['total_rows']:,}")
    print(f"Total columns:              {meta['total_columns']:,}")
    print(f"Rows with ANY null/empty:   {meta['rows_with_any_null_or_empty']:,}")
    print(f"Rows with ALL null/empty:   {meta['rows_with_all_null_or_empty']:,}")

    print("\n=== Completeness ===")
    comp = ["column", "type", "non_null_count", "null_count", "empty_string_count", "null_or_empty_count", "unique"]
    _print_table(comp, records, numeric_cols=comp[2:])

    numeric = [r for r in records if r["type"] in ("integer", "decimal")]
    if numeric:
        print("\n=== Numeric columns ===")
        h = ["column", "mean", "median", "std", "min", "max"]
        _print_table(h, numeric, numeric_cols=h[1:])
    print(f"\n(engine: {engine}, encoding: {encoding}, {seconds:.2f}s)")
    print("null = blank field or a missing marker like NA/NULL; empty = only spaces")


def write_output(out_path, records, meta):
    """Per-column summary CSV, followed by the file-level totals as extra rows at the end."""
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for r in records:
            w.writerow(["" if r[k] is None or (isinstance(r[k], float) and math.isnan(r[k])) else r[k] for k in FIELDS])
        w.writerow([])
        for k, v in meta.items():
            w.writerow([k, v])


def default_output_path(csv_path):
    """data.csv -> data_snapshot.csv, in the same folder as the input file."""
    p = Path(csv_path)
    return str(p.with_name(p.stem + "_snapshot.csv"))


def save_results(out_path, records, meta):
    try:
        write_output(out_path, records, meta)
    except OSError as e:
        reason = e.strerror or str(e)
        tip = " If the file is open in another program, close it and try again." if isinstance(e, PermissionError) else ""
        print(f"Could not save to {out_path}: {reason}.{tip}")
        return False
    print(f"Results saved to: {out_path}")
    return True


def _ask_yes_no(question):
    """Returns True for yes, False for no (Enter counts as no). None if input ends."""
    while True:
        try:
            answer = input(question).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no", ""):
            return False
        print("Please type y or n.")


def offer_to_save(csv_path, records, meta):
    """After the report: ask whether to save it, then where (Enter accepts the suggested name)."""
    print()
    if not _ask_yes_no("Save these results to a CSV file? (y/N): "):
        return
    suggested = default_output_path(csv_path)
    while True:
        try:
            text = _prompt_for_path(f"Save as (Enter for {suggested}): ")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        out = clean_path(text) if text.strip() else suggested
        if os.path.isdir(out):
            out = os.path.join(out, os.path.basename(suggested))
        if not out.lower().endswith(".csv"):
            out += ".csv"
        if os.path.exists(out):
            overwrite = _ask_yes_no(f"{out} already exists. Replace it? (y/N): ")
            if overwrite is None:
                return
            if not overwrite:
                continue
        if save_results(out, records, meta):
            return
        if not _ask_yes_no("Try a different name? (y/N): "):
            return


# ---------------------------------------------------------------- main
def _numeric_share(path, encoding, sample_rows=1000):
    """Share of columns whose first rows are all numbers (blanks and NA markers ignored)."""
    with open(path, newline="", encoding=encoding) as f:
        reader = csv.reader(f)
        header = next(reader, [])
        if not header:
            return 0.0
        numeric = [True] * len(header)
        seen = [False] * len(header)
        for k, row in enumerate(reader):
            if k >= sample_rows:
                break
            for i, v in enumerate(row[: len(header)]):
                if not numeric[i] or v in NA_TOKENS or not v.strip():
                    continue
                seen[i] = True
                try:
                    float(v)
                except ValueError:
                    numeric[i] = False
    return sum(n and s for n, s in zip(numeric, seen)) / len(header)


def choose_engine(requested, path, encoding):
    if requested == "python":
        return "python"
    if requested == "auto":
        if os.path.getsize(path) < AUTO_PANDAS_MIN_BYTES:
            return "python"
        if _numeric_share(path, encoding) < AUTO_PANDAS_MIN_NUMERIC_SHARE:
            return "python"
    try:
        import pandas  # noqa: F401  (can fail with ImportError or a Windows "DLL load failed" policy block)
        return "pandas"
    except Exception as e:
        if requested == "pandas":
            print(f"pandas could not be loaded ({type(e).__name__}); using standard Python instead.")
        return "python"


def main():
    parser = argparse.ArgumentParser(description="Summarize a CSV (per-column stats + null/empty counts).")
    parser.add_argument("csv", nargs="?", help="Path to input CSV file (optional). If omitted, you'll be prompted.")
    parser.add_argument("--output", "-o", help="Save the results to this CSV file without asking")
    parser.add_argument("--nrows", type=int, default=None, help="Only read this many rows (for large files)")
    parser.add_argument("--engine", choices=["auto", "pandas", "python"], default="auto",
                        help="auto (default) uses pandas only for large, mostly-numeric files, where it is faster")
    args = parser.parse_args()

    interactive = not args.csv
    csv_path = clean_path(args.csv) if args.csv else None
    if interactive:
        while True:
            try:
                text = _prompt_for_path("Enter path to CSV file (or 'q' to quit): ")
            except (EOFError, KeyboardInterrupt):
                print("\nNo file provided. Exiting.")
                return 0
            if text.strip().lower() in ("q", "quit", ""):
                print("No file provided. Exiting.")
                return 0
            p = clean_path(text)
            if os.path.isfile(p):
                csv_path = p
                break
            print(f"File not found: {p}. Try again (tip: you can paste a path with quotes, or drag the file in).")
    elif not os.path.isfile(csv_path):
        print(f"File not found: {csv_path}")
        return 1

    status = 0
    try:
        start = time.perf_counter()
        encoding = detect_encoding(csv_path)
        engine = choose_engine(args.engine, csv_path, encoding)
        summarize = summarize_pandas if engine == "pandas" else summarize_python
        records, meta = summarize(csv_path, encoding, args.nrows)
        elapsed = time.perf_counter() - start
        print_report(csv_path, records, meta, engine, encoding, elapsed, args.nrows)
    except SnapshotError as e:
        print(f"Could not summarize {os.path.basename(csv_path)}: {e}")
        return 1
    except (OSError, csv.Error) as e:
        print(f"Could not read {os.path.basename(csv_path)}: {e}")
        return 1

    if args.output:  # saved without asking
        print()
        if not save_results(clean_path(args.output), records, meta):
            status = 1
    elif sys.stdin.isatty():  # only ask when someone is at the keyboard (not in scripts)
        offer_to_save(csv_path, records, meta)
    return status


if __name__ == "__main__":
    sys.exit(main())
