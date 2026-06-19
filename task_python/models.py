# models.py — TASK (Teacher Advanced Scheduling Key)
# Pydantic v2 data models replacing the JS in-memory objects.

from __future__ import annotations

from typing import Annotated, Optional, Union
from pydantic import BaseModel, Field, field_validator, model_validator

from constants import (
    ADMIN_ROLES,
    DAYS,
    GRADE_LEVELS,
    SCHOOL_BLOCK_SIZE,
    SCHOOL_HRS_PER_DAY,
    SCHOOL_MAX_HRS_REGULAR,
    SUBJECT_TYPES,
    TEACH_PERIODS,
    VALID_CLUSTER_COLORS,
)

# ---------------------------------------------------------------------------
# ID counter (mirrors JS nextIds object)
# ---------------------------------------------------------------------------

class NextIds(BaseModel):
    teacher: int = 1
    room: int = 1
    section: int = 1
    constraint: int = 5   # starts at 5 — IDs 1–4 are reserved for built-in constraints
    subject: int = 1
    faculty: int = 1
    cluster: int = 1

    def uid(self, key: str) -> int:
        val = getattr(self, key)
        setattr(self, key, val + 1)
        return val


# ---------------------------------------------------------------------------
# Faculty member (master personnel list)
# ---------------------------------------------------------------------------

class Faculty(BaseModel):
    id: int
    lastName: str
    firstName: str
    mi: str = ""
    empId: str = ""
    dept: str = ""
    role: str = "None"
    office: Optional[int] = None   # section ID of advisory class

    @property
    def full_name(self) -> str:
        mi = f" {self.mi}" if self.mi else ""
        return f"{self.lastName}, {self.firstName}{mi}"

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ADMIN_ROLES:
            raise ValueError(f"role must be one of {ADMIN_ROLES}")
        return v


class FacultyCreate(BaseModel):
    lastName: str
    firstName: str
    mi: str = ""
    empId: str = ""
    dept: str = ""
    role: str = "None"
    office: Optional[int] = None


# ---------------------------------------------------------------------------
# Cluster (specialisation track / section grouping)
# ---------------------------------------------------------------------------

class Cluster(BaseModel):
    id: int
    name: str
    color: str = "badge-blue"
    sectionIds: list[int] = Field(default_factory=list)

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str) -> str:
        if v not in VALID_CLUSTER_COLORS:
            return "badge-blue"
        return v


class ClusterCreate(BaseModel):
    name: str
    color: str = "badge-blue"
    sectionIds: list[int] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Section / class
# ---------------------------------------------------------------------------

class Section(BaseModel):
    id: int
    name: str
    grade: str = "Grade 11"
    students: int = 40
    roomCode: str = ""
    clusterId: Optional[int] = None

    @field_validator("grade")
    @classmethod
    def validate_grade(cls, v: str) -> str:
        if v not in GRADE_LEVELS:
            raise ValueError(f"grade must be one of {GRADE_LEVELS}")
        return v


class SectionCreate(BaseModel):
    name: str
    grade: str = "Grade 11"
    students: int = 40
    roomCode: str = ""
    clusterId: Optional[int] = None


# ---------------------------------------------------------------------------
# Subject registry
# ---------------------------------------------------------------------------

class Subject(BaseModel):
    id: int
    name: str
    code: str = ""
    type: str = "core"      # 'core' | 'core_special' | 'elective'
    grade: str = "All"
    termHrs: list[int] = Field(default_factory=lambda: [54, 53, 53])
    clusterId: Optional[int] = None     # only used for electives

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in SUBJECT_TYPES:
            raise ValueError(f"type must be one of {SUBJECT_TYPES}")
        return v

    @field_validator("termHrs")
    @classmethod
    def validate_term_hrs(cls, v: list[int]) -> list[int]:
        if len(v) != 3:
            raise ValueError("termHrs must have exactly 3 elements [t1, t2, t3]")
        return [max(0, h) for h in v]

    @property
    def total_hrs(self) -> int:
        return sum(self.termHrs)

    @property
    def type_label(self) -> str:
        return {
            "core": "Core",
            "core_special": "Core Special",
            "elective": "Elective",
        }.get(self.type, self.type)


class SubjectCreate(BaseModel):
    name: str
    code: str = ""
    type: str = "core"
    grade: str = "All"
    termHrs: list[int] = Field(default_factory=lambda: [54, 53, 53])
    clusterId: Optional[int] = None


# ---------------------------------------------------------------------------
# Room
# ---------------------------------------------------------------------------

class Room(BaseModel):
    id: int
    name: str
    type: str = "Regular Classroom"
    capacity: int = 40


class RoomCreate(BaseModel):
    name: str
    type: str = "Regular Classroom"
    capacity: int = 40


# ---------------------------------------------------------------------------
# Teacher
# ---------------------------------------------------------------------------

class Teacher(BaseModel):
    id: int
    name: str
    subject: str
    subject2: Optional[str] = None
    dept: str = ""
    empId: str = ""
    maxHrs: int = SCHOOL_MAX_HRS_REGULAR
    role: str = "None"
    clusterId: Optional[int] = None     # primary cluster
    clusterId2: Optional[int] = None    # secondary cluster (for 2nd subject)
    hrsPerDay: int = SCHOOL_HRS_PER_DAY
    blockSize: int = SCHOOL_BLOCK_SIZE
    advisorySectionId: Optional[int] = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ADMIN_ROLES:
            raise ValueError(f"role must be one of {ADMIN_ROLES}")
        return v

    def role_credit(self) -> int:
        """Administrative roles count as 1 equivalent teaching hour."""
        return 1 if self.role and self.role != "None" else 0


class TeacherCreate(BaseModel):
    name: str
    subject: str
    subject2: Optional[str] = None
    dept: str = ""
    empId: str = ""
    maxHrs: int = SCHOOL_MAX_HRS_REGULAR
    role: str = "None"
    clusterId: Optional[int] = None
    clusterId2: Optional[int] = None
    hrsPerDay: int = SCHOOL_HRS_PER_DAY
    blockSize: int = SCHOOL_BLOCK_SIZE
    advisorySectionId: Optional[int] = None


# ---------------------------------------------------------------------------
# Schedule entry
# ---------------------------------------------------------------------------

class ScheduleEntry(BaseModel):
    key: str            # "{teacherId}|{day}|{period}" (|s2 suffix for 2nd subject)
    teacherId: int
    subject: str
    day: str
    period: str
    roomId: Optional[int] = None
    sectionId: Optional[int] = None
    term: int = 1
    isFridayCompensation: bool = False
    isSubject2: bool = False

    @field_validator("day")
    @classmethod
    def validate_day(cls, v: str) -> str:
        if v not in DAYS:
            raise ValueError(f"day must be one of {DAYS}")
        return v

    @field_validator("period")
    @classmethod
    def validate_period(cls, v: str) -> str:
        if v not in TEACH_PERIODS:
            raise ValueError(f"period must be a valid teaching period, got '{v}'")
        return v

    @classmethod
    def make_key(
        cls,
        teacher_id: int,
        day: str,
        period: str,
        is_subject2: bool = False,
    ) -> str:
        base = f"{teacher_id}|{day}|{period}"
        return f"{base}|s2" if is_subject2 else base


class ScheduleEntryCreate(BaseModel):
    teacherId: int
    subject: str
    day: str
    period: str
    roomId: Optional[int] = None
    sectionId: Optional[int] = None
    term: int = 1
    isSubject2: bool = False
    # Optional second subject in same slot
    subject2: Optional[str] = None
    sectionId2: Optional[int] = None


# ---------------------------------------------------------------------------
# Constraints
# ---------------------------------------------------------------------------

class PairedTeacher(BaseModel):
    """One teacher-A / teacher-B pair for the alternating-pair constraint."""
    label: int
    teacher1Id: int
    teacher2Id: int
    subject1: str = "Effective Communication"
    subject2: str = "Mabisang Komunikasyon"


class Constraint(BaseModel):
    id: int
    # teacherId can be an integer teacher ID, the string 'ALL', or 'PAIR'
    teacherId: Union[int, str]
    type: str   # see CONSTRAINT_TYPES below

    # type == 'unavailable'
    day: Optional[str] = None
    period: Optional[str] = None

    # type == 'max_per_day' | 'max_per_week'
    max: Optional[int] = None

    # type == 'preferred_section'
    sectionIdsPrimary: list[int] = Field(default_factory=list)
    sectionIdsSecondary: list[int] = Field(default_factory=list)

    # type == 'blocked_section'
    sectionId: Optional[int] = None

    # type == 'paired_teachers'
    pairs: list[PairedTeacher] = Field(default_factory=list)

    CONSTRAINT_TYPES: Annotated[
        set[str],
        Field(default={
            "unavailable",
            "max_per_day",
            "no_consecutive",
            "preferred_section",
            "max_per_week",
            "blocked_section",
            "paired_teachers",
        }),
    ] = Field(exclude=True, default=frozenset())

    model_config = {"arbitrary_types_allowed": True}


class ConstraintCreate(BaseModel):
    teacherId: Union[int, str]
    type: str
    day: Optional[str] = None
    period: Optional[str] = None
    max: Optional[int] = None
    sectionIdsPrimary: list[int] = Field(default_factory=list)
    sectionIdsSecondary: list[int] = Field(default_factory=list)
    sectionId: Optional[int] = None
    pairs: list[PairedTeacher] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Default constraints (school-wide, always present)
# ---------------------------------------------------------------------------

DEFAULT_CONSTRAINTS: list[Constraint] = [
    Constraint(id=3, teacherId="ALL", type="max_per_day", max=6),
    Constraint(id=4, teacherId="ALL", type="max_per_week", max=28),
]


# ---------------------------------------------------------------------------
# Full application state  (serialised to / from JSON)
# ---------------------------------------------------------------------------

class AppState(BaseModel):
    teachers: list[Teacher] = Field(default_factory=list)
    rooms: list[Room] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    constraints: list[Constraint] = Field(
        default_factory=lambda: [c.model_copy() for c in DEFAULT_CONSTRAINTS]
    )
    subjects: list[Subject] = Field(default_factory=list)
    faculty: list[Faculty] = Field(default_factory=list)
    clusters: list[Cluster] = Field(default_factory=list)
    # schedule is a dict keyed by entry.key
    schedule: dict[str, ScheduleEntry] = Field(default_factory=dict)
    nextIds: NextIds = Field(default_factory=NextIds)
    currentTerm: int = 1

    # ------------------------------------------------------------------
    # Lookup helpers (mirror JS getT / getR / getSec / getSubj)
    # ------------------------------------------------------------------

    def get_teacher(self, teacher_id: int) -> Optional[Teacher]:
        return next((t for t in self.teachers if t.id == teacher_id), None)

    def get_room(self, room_id: int) -> Optional[Room]:
        return next((r for r in self.rooms if r.id == room_id), None)

    def get_section(self, section_id: int) -> Optional[Section]:
        return next((s for s in self.sections if s.id == section_id), None)

    def get_subject(self, name_or_id: Union[str, int]) -> Optional[Subject]:
        return next(
            (s for s in self.subjects if s.id == name_or_id or s.name == name_or_id),
            None,
        )

    def get_cluster(self, cluster_id: int) -> Optional[Cluster]:
        return next((c for c in self.clusters if c.id == cluster_id), None)

    def get_faculty(self, faculty_id: int) -> Optional[Faculty]:
        return next((f for f in self.faculty if f.id == faculty_id), None)

    # ------------------------------------------------------------------
    # Scheduling helpers
    # ------------------------------------------------------------------

    def scheduled_entries_for(self, teacher_id: int) -> list[ScheduleEntry]:
        return [e for e in self.schedule.values() if e.teacherId == teacher_id]

    def effective_hrs(self, teacher: Teacher) -> int:
        """Scheduled slots + administrative role credit."""
        slots = len([e for e in self.schedule.values()
                     if e.teacherId == teacher.id and not e.isSubject2])
        return slots + teacher.role_credit()

    def scheduled_hrs_for_subject(self, name: str) -> int:
        return sum(1 for e in self.schedule.values() if e.subject == name)

    def scheduled_hrs_for_subject_by_term(self, name: str, term: int) -> int:
        return sum(
            1 for e in self.schedule.values()
            if e.subject == name and (e.term or self.currentTerm) == term
        )

    def section_weekly_total(self, section_id: int) -> int:
        return sum(1 for e in self.schedule.values() if e.sectionId == section_id)


# ---------------------------------------------------------------------------
# API response models
# ---------------------------------------------------------------------------

class ConflictItem(BaseModel):
    type: str
    msg: str
    a_key: Optional[str] = None   # schedule key of entry A
    b_key: Optional[str] = None   # schedule key of entry B (if applicable)
    teacherId: Optional[int] = None
    day: Optional[str] = None


class SlotCheckResult(BaseModel):
    available: bool
    issues: list[str]


class AutoScheduleResult(BaseModel):
    added: int
    skipped: int
    conflicts_remaining: int
    report: list[dict]
