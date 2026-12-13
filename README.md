# Data_Snapshot
A Python command-line utility that gives a quick profile of a CSV file for data quality checks and data profiling.

<img src="Screenshot.png" alt="Data Snapshot" width="850">

## Features
- File summary: row and column counts, and rows with any or all values missing.
- For each column: type, filled, null and empty counts, and distinct values.
- Number columns: mean, median, standard deviation, min and max.
- Option to save the results to a CSV file.
- Works with files saved on Windows

## Requirements
- Python 3.10+
- Optional: `pandas` (faster on large, mostly numeric files) and `prompt_toolkit` (Tab to complete file paths). Install with `pip install -r requirements.txt`.

## How to use it
1. Open a command prompt in the folder with `DataSnapshot.py`.
2. Start the tool:
   - **Windows:** `py DataSnapshot.py`
   - **Mac:** `python3 DataSnapshot.py`
3. Answer the prompts:

| Prompt | What to do |
|---|---|
| `Enter path to CSV file (or 'q' to quit):` | Paste the file's path and press Enter. On Windows, right-click the file → **Copy as path** (the quotes are fine). On a Mac, drag the file into the window. Type `q` to quit. |
| *(the results are shown)* | |
| `Save these results to a CSV file? (y/N):` | Type `y` to save, or press Enter to skip. |
| `Save as (Enter for <name>_snapshot.csv):` | Press Enter to save next to the original file, or type a different name or folder. |

Example:
```
> py DataSnapshot.py
Enter path to CSV file (or 'q' to quit): "C:\Users\you\Documents\sales.csv"

=== File summary: sales.csv ===
Total rows:                 406
...

Save these results to a CSV file? (y/N): y
Save as (Enter for C:\Users\you\Documents\sales_snapshot.csv):
Results saved to: C:\Users\you\Documents\sales_snapshot.csv
```
## Saving results
- `.csv` is added if you leave it off.
- You're asked before an existing file is replaced.
- The saved file has one row per column, then the file totals at the end.

## Sample data
`sample_data.csv` is a made-up test file of 15,000 store orders (11 columns). It has gaps and messy values on purpose, so every part of the report has something to show:
- blank fields, plus `NA`, `N/A` and `NULL` markers
- names that are only spaces, or have extra spaces around them
- whole numbers, decimals, True/False values and text
- optional columns that are mostly blank (`discount`, `notes`, `legacy_code`)
- 5 fully blank rows

## What the numbers mean
- **Null:** a blank field, or a missing marker like `NA`, `N/A`, `NULL`, `NaN`, `None` or `#N/A`.
- **Empty:** a field with only spaces.
- **Null or empty:** either one.
- Values are trimmed before counting, so `" Alice"` and `"Alice"` are the same.
- **Types:** integer (whole numbers), decimal, boolean (True/False), text, or empty (no values).
- `1,234` counts as text. Remove the commas to treat it as a number.

## Speed
- Standard Python handles a 1-million-row, 4-column file in about 3 seconds.
- pandas is about 30% faster on large files (over 10 MB) that are mostly numbers, so the tool uses it there if it's installed. Everywhere else, standard Python is faster.
- If pandas is missing or Windows blocks it, standard Python is used automatically. Both give the same results.

## Quick troubleshooting
- **"File not found":** check the path, or copy it with right-click → **Copy as path** and paste it.
- **"Line N has X fields but the header has Y":** that row has extra commas. Fix the row or quote the value.
- **"Could not save … close it and try again":** the output file is open in another program. Close it, then save again.
- **`python` isn't recognised (Windows):** use `py`, or reinstall Python with **Add Python to PATH** checked.

## License
MIT. See [LICENSE](LICENSE).

## Updates
**v2.0 (2026-12-12)**
- Runs on standard Python. Pandas is now optional and used only where it's faster to optimize performance (large files).
- Added a prompt to save the results to CSV after the report. Saved files now include the file totals.
- Handles Windows files with accented characters, empty files, bad rows and quoted paths without crashing.
- Shows each column's type, and splits the report into three short tables.
- `requirements.txt` reflects current version with optional packages
- Removed the most common value (top and top frequency) from the results.

**v1.0 (2026-01-04)**
- First release.
