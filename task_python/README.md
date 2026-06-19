# TASK – Teacher Advanced Scheduling Key

A FastAPI REST API for managing school timetables. Handles teachers, sections, subjects, rooms, clusters, faculty, and constraints, plus an auto-scheduler that fills the timetable in one call.

## Requirements

- Python 3.10+
- Dependencies listed in `requirements.txt`

## Setup

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Then open <http://localhost:8000/docs> for the interactive Swagger UI.

## API overview

| Tag | What it manages |
|---|---|
| `teachers` | Teacher roster, load tracking, bulk operations |
| `sections` | Class sections and grade levels |
| `subjects` | Subject catalogue with per-term hour targets |
| `rooms` | Room inventory |
| `clusters` | Specialisation tracks that group sections and teachers |
| `faculty` | Master personnel list (separate from the scheduling roster) |
| `constraints` | School-wide and custom scheduling rules |
| `schedule` | Individual slot assignments and conflict checks |
| `auto-schedule` | One-call timetable generation |
| `term` | Active term switching (Terms 1–3) |
| `term-tracker` | Progress report: scheduled vs required hours per subject |
| `import` | Batch CSV import for teachers and sections |
| `meta` | Health check, full state export, stats, reset |

## Data persistence

State is saved to `task_data.json` in the working directory after every write operation. Delete the file to start fresh (or call `POST /reset`).
