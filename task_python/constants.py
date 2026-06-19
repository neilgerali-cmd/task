# constants.py — TASK (Teacher Advanced Scheduling Key)
# Ported from the original JavaScript app's DATA CONSTANTS section.

DAYS: list[str] = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
]

# All time slots in display order, including break rows
PERIODS: list[str] = [
    "7:00-8:00 AM",
    "8:00-9:00 AM",
    "MORNING BREAK",       # 9:00–9:30 AM
    "9:30-10:30 AM",
    "10:30-11:30 AM",
    "LUNCH BREAK",         # 11:30 AM–12:15 PM
    "12:15-1:15 PM",
    "1:15-2:15 PM",
    "AFTERNOON BREAK",     # 2:15–2:30 PM
    "2:30-3:30 PM",
    "3:30-4:30 PM",
]

BREAK_PERIODS: set[str] = {
    "MORNING BREAK",
    "LUNCH BREAK",
    "AFTERNOON BREAK",
}

# Only real teaching periods (no breaks)
TEACH_PERIODS: list[str] = [p for p in PERIODS if p not in BREAK_PERIODS]

BREAK_LABELS: dict[str, str] = {
    "MORNING BREAK":    "Morning Break (9:00–9:30 AM)",
    "LUNCH BREAK":      "Lunch Break (11:30 AM–12:15 PM)",
    "AFTERNOON BREAK":  "Afternoon Break (2:15–2:30 PM)",
}

GRADE_LEVELS: list[str] = [
    "All",
    "Grade 7",
    "Grade 8",
    "Grade 9",
    "Grade 10",
    "Grade 11",
    "Grade 12",
]

ADMIN_ROLES: list[str] = [
    "None",
    "Class Adviser",
    "Head Teacher",
    "Department Head",
    "Grade Level Coordinator",
    "Club Adviser",
    "Special Duty",
]

SUBJECT_TYPES: list[str] = ["core", "core_special", "elective"]

VALID_CLUSTER_COLORS: list[str] = [
    "badge-blue", "badge-teal", "badge-purple", "badge-amber",
    "badge-green", "badge-red", "badge-rose", "badge-orange",
    "badge-yellow", "badge-lime", "badge-emerald", "badge-cyan",
    "badge-sky", "badge-indigo", "badge-violet", "badge-fuchsia",
    "badge-pink", "badge-stone", "badge-slate", "badge-gold", "badge-coral",
]

# School-wide scheduling defaults
SCHOOL_MAX_HRS_REGULAR: int = 28   # standard weekly teaching load
SCHOOL_MAX_HRS_ADVISER: int = 27   # 26.75 actual + 0.25 role credit ≈ 28 effective
SCHOOL_MAX_PER_DAY: int = 6        # default max teaching hours per day
SCHOOL_HRS_PER_DAY: int = 6        # default hrs/day Mon–Thu
SCHOOL_BLOCK_SIZE: int = 2         # default consecutive hours per section visit
SECTION_WEEKLY_CAP: int = 30       # max slots a section can receive per week

STORAGE_FILE: str = "task_data.json"
STORAGE_KEY: str = "task_v1"
