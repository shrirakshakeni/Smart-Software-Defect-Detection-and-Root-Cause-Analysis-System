# BugDetector AI

Finds defects in Python, Java, JavaScript and C programs, explains the probable
root cause and suggests fixes. Built with Streamlit.

## Run

Double-click `run.bat`, or:

```
py -m pip install -r requirements.txt
py -m streamlit run app.py
```

The app opens at http://localhost:8501. The first start trains the models if
they are missing (about 20 seconds).

Requires Python 3.10+. These tools are optional, but each adds compiler-level
diagnostics for its language: `javac` (Java), `node` (JavaScript), `gcc` or
`clang` (C). Submitted code is compiled or parsed, never executed.

## How it works

1. **Validation** - size, binary content, language (selection, extension, content)
2. **Static analysis** - compiler or parser, data-flow / value tracking, logic rules
3. **Root cause** - error names in the logs, then the log classifier, then the findings
4. **Defect risk** - Random Forest on code metrics (XGBoost for comparison)
5. **Fault localisation** - Ochiai scores from test-coverage JSON (optional)
6. **Fixes and reports** - suggestions, plus PDF / JSON / CSV export

A finding counts as a *bug* when its severity is Medium or higher and it is not
style advice (`analyzers/common.py`, `is_bug`). The rule is the same for every language.

## Layout

| Folder | Contents |
| --- | --- |
| `app.py`, `_pages/`, `components/` | User interface |
| `analyzers/` | One analyzer per language, plus shared checks |
| `backend/` | Pipeline, validation, root cause, fixes, fault localisation |
| `ml/`, `nlp/`, `evaluation/` | Models, text processing, metrics |
| `database/` | SQLite storage |
| `reports/` | PDF, JSON and CSV export |
| `tests/` | `run_tests.bat` runs everything on a temporary database |

## Limits

- Models are trained on synthetic data. Log messages come from shared templates,
  so their near-perfect test scores do not predict real-world accuracy.
- Static analysis cannot find every bug. "No Bugs" means that no check fired.
- Each file is analysed on its own; other project files and external libraries
  are not visible.
