# main.py — TASK (Teacher Advanced Scheduling Key)
# FastAPI REST API — replaces the HTML/JS single-page app with a backend
# that exposes all CRUD operations and scheduling logic as HTTP endpoints.
#
# Run with:
#   uvicorn main:app --reload
# Then open http://localhost:8000/docs for the interactive Swagger UI.

from __future__ import annotations

from typing import Optional, Union

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

import scheduler
import storage
from constants import TEACH_PERIODS
from models import (
    AppState,
    AutoScheduleResult,
    ClusterCreate,
    ConflictItem,
    Constraint,
    ConstraintCreate,
    FacultyCreate,
    RoomCreate,
    ScheduleEntry,
    ScheduleEntryCreate,
    SectionCreate,
    SlotCheckResult,
    SubjectCreate,
    TeacherCreate,
)

app = FastAPI(
    title="TASK – Teacher Advanced Scheduling Key",
    description=(
        "REST API for the TASK school timetable system. "
        "Manages teachers, sections, subjects, rooms, clusters, faculty, "
        "constraints, and the live schedule."
    ),
    version="2.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],     # tighten in production
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------

def _state() -> AppState:
    return storage.get_state()


def _save() -> None:
    storage.save_state()


# ---------------------------------------------------------------------------
# Root / health
# ---------------------------------------------------------------------------

@app.get("/", tags=["meta"])
def root():
    return {"app": "TASK", "version": "2.1.0", "status": "ok"}


@app.get("/state", tags=["meta"], response_model=AppState)
def get_full_state():
    """Return the complete application state (useful for debugging / export)."""
    return _state()


@app.post("/reset", tags=["meta"], response_model=AppState)
def reset():
    """Wipe all data and restore defaults."""
    return storage.reset_state()


# ---------------------------------------------------------------------------
# Teachers  /teachers
# ---------------------------------------------------------------------------

@app.get("/teachers", tags=["teachers"])
def list_teachers(search: str = Query("", description="Filter by name, subject, dept, empId")):
    state = _state()
    teachers = sorted(state.teachers, key=lambda t: t.name)
    if search:
        q = search.lower()
        teachers = [
            t for t in teachers
            if q in t.name.lower()
            or q in (t.subject or "").lower()
            or q in (t.subject2 or "").lower()
            or q in (t.dept or "").lower()
            or q in (t.empId or "").lower()
        ]
    return teachers


@app.post("/teachers", tags=["teachers"], status_code=201)
def add_teacher(payload: TeacherCreate):
    state = _state()
    dup = next(
        (t for t in state.teachers if t.name.lower() == payload.name.lower()), None
    )
    if dup:
        raise HTTPException(400, f'A teacher named "{dup.name}" already exists.')
    tid = state.nextIds.uid("teacher")
    from models import Teacher
    teacher = Teacher(id=tid, **payload.model_dump())
    state.teachers.append(teacher)
    state.teachers.sort(key=lambda t: t.name)
    _save()
    return teacher


@app.get("/teachers/{teacher_id}", tags=["teachers"])
def get_teacher(teacher_id: int):
    t = _state().get_teacher(teacher_id)
    if not t:
        raise HTTPException(404, f"Teacher {teacher_id} not found")
    return t


@app.put("/teachers/{teacher_id}", tags=["teachers"])
def update_teacher(teacher_id: int, payload: TeacherCreate):
    state = _state()
    teacher = state.get_teacher(teacher_id)
    if not teacher:
        raise HTTPException(404, f"Teacher {teacher_id} not found")
    dup = next(
        (t for t in state.teachers if t.name.lower() == payload.name.lower() and t.id != teacher_id), None
    )
    if dup:
        raise HTTPException(400, f'A teacher named "{dup.name}" already exists.')
    for field, value in payload.model_dump().items():
        setattr(teacher, field, value)
    state.teachers.sort(key=lambda t: t.name)
    _save()
    return teacher


@app.delete("/teachers/{teacher_id}", tags=["teachers"])
def delete_teacher(teacher_id: int):
    state = _state()
    teacher = state.get_teacher(teacher_id)
    if not teacher:
        raise HTTPException(404, f"Teacher {teacher_id} not found")
    state.teachers = [t for t in state.teachers if t.id != teacher_id]
    # Remove all scheduled slots for this teacher
    for key in [k for k, e in state.schedule.items() if e.teacherId == teacher_id]:
        del state.schedule[key]
    _save()
    return {"deleted": teacher_id}


@app.post("/teachers/bulk-max-hrs", tags=["teachers"])
def bulk_set_max_hrs(target: int = Query(..., ge=1, le=40)):
    """Set Max Hrs/Week for every teacher (adviser roles get target-1)."""
    state = _state()
    adviser_target = max(target - 1, 1)
    for t in state.teachers:
        t.maxHrs = adviser_target if (t.role and t.role != "None") else target
    _save()
    return {"updated": len(state.teachers), "target": target}


@app.post("/teachers/bulk-reset-subjects", tags=["teachers"])
def bulk_reset_subjects():
    """Clear Primary Subject, 2nd Subject, and cluster assignments from all teachers."""
    state = _state()
    for t in state.teachers:
        t.subject = ""
        t.subject2 = None
        t.clusterId = None
        t.clusterId2 = None
    _save()
    return {"reset": len(state.teachers)}


# ---------------------------------------------------------------------------
# Teacher load summary
# ---------------------------------------------------------------------------

@app.get("/teachers/{teacher_id}/load", tags=["teachers"])
def teacher_load(teacher_id: int):
    state = _state()
    teacher = state.get_teacher(teacher_id)
    if not teacher:
        raise HTTPException(404)
    scheduled = len([e for e in state.schedule.values() if e.teacherId == teacher_id and not e.isSubject2])
    credit = teacher.role_credit()
    effective = scheduled + credit
    pct = round((effective / max(teacher.maxHrs, 1)) * 100)
    return {
        "teacherId": teacher_id,
        "name": teacher.name,
        "scheduled": scheduled,
        "roleCredit": credit,
        "effective": effective,
        "maxHrs": teacher.maxHrs,
        "loadPct": pct,
    }


# ---------------------------------------------------------------------------
# Rooms  /rooms
# ---------------------------------------------------------------------------

@app.get("/rooms", tags=["rooms"])
def list_rooms():
    state = _state()
    entries = list(state.schedule.values())
    return [
        {**r.model_dump(), "slotsUsed": sum(1 for e in entries if e.roomId == r.id)}
        for r in state.rooms
    ]


@app.post("/rooms", tags=["rooms"], status_code=201)
def add_room(payload: RoomCreate):
    state = _state()
    if not payload.name:
        raise HTTPException(400, "Room name is required")
    rid = state.nextIds.uid("room")
    from models import Room
    room = Room(id=rid, **payload.model_dump())
    state.rooms.append(room)
    _save()
    return room


@app.delete("/rooms/{room_id}", tags=["rooms"])
def delete_room(room_id: int):
    state = _state()
    if not state.get_room(room_id):
        raise HTTPException(404, f"Room {room_id} not found")
    state.rooms = [r for r in state.rooms if r.id != room_id]
    for e in state.schedule.values():
        if e.roomId == room_id:
            e.roomId = None
    _save()
    return {"deleted": room_id}


# ---------------------------------------------------------------------------
# Sections  /sections
# ---------------------------------------------------------------------------

@app.get("/sections", tags=["sections"])
def list_sections(search: str = Query("")):
    state = _state()
    secs = state.sections
    if search:
        q = search.lower()
        secs = [s for s in secs if q in s.name.lower() or q in s.grade.lower()]
    entries = list(state.schedule.values())
    return [
        {**s.model_dump(), "classCount": sum(1 for e in entries if e.sectionId == s.id)}
        for s in secs
    ]


@app.post("/sections", tags=["sections"], status_code=201)
def add_section(payload: SectionCreate):
    state = _state()
    dup = next(
        (s for s in state.sections if s.name.lower() == payload.name.lower() and s.grade == payload.grade),
        None,
    )
    if dup:
        raise HTTPException(400, f'Section "{dup.name}" already exists for {dup.grade}.')
    sid = state.nextIds.uid("section")
    from models import Section
    sec = Section(id=sid, **payload.model_dump())
    state.sections.append(sec)
    if sec.clusterId:
        cl = state.get_cluster(sec.clusterId)
        if cl and sec.id not in cl.sectionIds:
            cl.sectionIds.append(sec.id)
    _save()
    return sec


@app.put("/sections/{section_id}", tags=["sections"])
def update_section(section_id: int, payload: SectionCreate):
    state = _state()
    sec = state.get_section(section_id)
    if not sec:
        raise HTTPException(404, f"Section {section_id} not found")
    dup = next(
        (s for s in state.sections if s.name.lower() == payload.name.lower() and s.grade == payload.grade and s.id != section_id),
        None,
    )
    if dup:
        raise HTTPException(400, f'Section "{dup.name}" already exists for {dup.grade}.')
    old_cluster = sec.clusterId
    new_cluster = payload.clusterId
    if old_cluster != new_cluster:
        for cl in state.clusters:
            cl.sectionIds = [i for i in cl.sectionIds if i != section_id]
        if new_cluster:
            cl = state.get_cluster(new_cluster)
            if cl and section_id not in cl.sectionIds:
                cl.sectionIds.append(section_id)
    for field, value in payload.model_dump().items():
        setattr(sec, field, value)
    _save()
    return sec


@app.delete("/sections/{section_id}", tags=["sections"])
def delete_section(section_id: int):
    state = _state()
    if not state.get_section(section_id):
        raise HTTPException(404)
    state.sections = [s for s in state.sections if s.id != section_id]
    for cl in state.clusters:
        cl.sectionIds = [i for i in cl.sectionIds if i != section_id]
    for e in state.schedule.values():
        if e.sectionId == section_id:
            e.sectionId = None
    _save()
    return {"deleted": section_id}


# ---------------------------------------------------------------------------
# Clusters  /clusters
# ---------------------------------------------------------------------------

@app.get("/clusters", tags=["clusters"])
def list_clusters():
    state = _state()
    result = []
    for cl in state.clusters:
        secs = [s for s in state.sections if cl.sectionIds and s.id in cl.sectionIds]
        teachers = [t for t in state.teachers if t.clusterId == cl.id]
        result.append({
            **cl.model_dump(),
            "sectionCount": len(secs),
            "teacherCount": len(teachers),
            "sections": [{"id": s.id, "name": s.name, "grade": s.grade, "students": s.students} for s in secs],
            "teachers": [{"id": t.id, "name": t.name} for t in teachers],
        })
    return result


@app.post("/clusters", tags=["clusters"], status_code=201)
def add_cluster(payload: ClusterCreate):
    state = _state()
    if not payload.name:
        raise HTTPException(400, "Cluster name required")
    cid = state.nextIds.uid("cluster")
    from models import Cluster
    cl = Cluster(id=cid, **payload.model_dump())
    state.clusters.append(cl)
    for sid in cl.sectionIds:
        sec = state.get_section(sid)
        if sec:
            sec.clusterId = cid
    _save()
    return cl


@app.put("/clusters/{cluster_id}", tags=["clusters"])
def update_cluster(cluster_id: int, payload: ClusterCreate):
    state = _state()
    cl = state.get_cluster(cluster_id)
    if not cl:
        raise HTTPException(404)
    old_sids = set(cl.sectionIds)
    new_sids = set(payload.sectionIds)
    cl.name = payload.name
    cl.color = payload.color
    cl.sectionIds = payload.sectionIds
    for sid in old_sids - new_sids:
        sec = state.get_section(sid)
        if sec and sec.clusterId == cluster_id:
            sec.clusterId = None
    for sid in new_sids:
        sec = state.get_section(sid)
        if sec:
            sec.clusterId = cluster_id
    _save()
    return cl


@app.delete("/clusters/{cluster_id}", tags=["clusters"])
def delete_cluster(cluster_id: int):
    state = _state()
    if not state.get_cluster(cluster_id):
        raise HTTPException(404)
    state.clusters = [c for c in state.clusters if c.id != cluster_id]
    for sec in state.sections:
        if sec.clusterId == cluster_id:
            sec.clusterId = None
    for t in state.teachers:
        if t.clusterId == cluster_id:
            t.clusterId = None
    _save()
    return {"deleted": cluster_id}


# ---------------------------------------------------------------------------
# Faculty  /faculty
# ---------------------------------------------------------------------------

@app.get("/faculty", tags=["faculty"])
def list_faculty(search: str = Query("")):
    state = _state()
    faculty = state.faculty
    if search:
        q = search.lower()
        faculty = [
            f for f in faculty
            if q in (f.lastName + " " + f.firstName + " " + (f.mi or "") + " " + (f.empId or "") + " " + (f.dept or "")).lower()
        ]
    return faculty


@app.post("/faculty", tags=["faculty"], status_code=201)
def add_faculty(payload: FacultyCreate):
    state = _state()
    dup = next(
        (f for f in state.faculty
         if f.lastName.lower() == payload.lastName.lower()
         and f.firstName.lower() == payload.firstName.lower()),
        None,
    )
    if dup:
        raise HTTPException(400, f'{dup.lastName}, {dup.firstName} already exists in the faculty roster.')
    fid = state.nextIds.uid("faculty")
    from models import Faculty
    member = Faculty(id=fid, **payload.model_dump())
    state.faculty.append(member)
    _save()
    return member


@app.put("/faculty/{faculty_id}", tags=["faculty"])
def update_faculty(faculty_id: int, payload: FacultyCreate):
    state = _state()
    member = state.get_faculty(faculty_id)
    if not member:
        raise HTTPException(404)
    for field, value in payload.model_dump().items():
        setattr(member, field, value)
    _save()
    return member


@app.delete("/faculty/{faculty_id}", tags=["faculty"])
def delete_faculty(faculty_id: int):
    state = _state()
    if not state.get_faculty(faculty_id):
        raise HTTPException(404)
    state.faculty = [f for f in state.faculty if f.id != faculty_id]
    _save()
    return {"deleted": faculty_id}


# ---------------------------------------------------------------------------
# Subjects  /subjects
# ---------------------------------------------------------------------------

@app.get("/subjects", tags=["subjects"])
def list_subjects(type_filter: str = Query("", alias="type")):
    state = _state()
    subs = state.subjects
    if type_filter:
        subs = [s for s in subs if s.type == type_filter]
    return [
        {
            **s.model_dump(),
            "scheduledHrs": [
                state.scheduled_hrs_for_subject_by_term(s.name, t) for t in (1, 2, 3)
            ],
        }
        for s in subs
    ]


@app.post("/subjects", tags=["subjects"], status_code=201)
def add_subject(payload: SubjectCreate):
    state = _state()
    dup = next((s for s in state.subjects if s.name.lower() == payload.name.lower()), None)
    if dup:
        raise HTTPException(400, f'Subject "{dup.name}" already exists.')
    sid = state.nextIds.uid("subject")
    from models import Subject
    subj = Subject(id=sid, **payload.model_dump())
    state.subjects.append(subj)
    _save()
    return subj


@app.put("/subjects/{subject_id}", tags=["subjects"])
def update_subject(subject_id: int, payload: SubjectCreate):
    state = _state()
    subj = next((s for s in state.subjects if s.id == subject_id), None)
    if not subj:
        raise HTTPException(404)
    for field, value in payload.model_dump().items():
        setattr(subj, field, value)
    _save()
    return subj


@app.delete("/subjects/{subject_id}", tags=["subjects"])
def delete_subject(subject_id: int):
    state = _state()
    if not next((s for s in state.subjects if s.id == subject_id), None):
        raise HTTPException(404)
    state.subjects = [s for s in state.subjects if s.id != subject_id]
    _save()
    return {"deleted": subject_id}


# ---------------------------------------------------------------------------
# Constraints  /constraints
# ---------------------------------------------------------------------------

@app.get("/constraints", tags=["constraints"])
def list_constraints():
    return _state().constraints


@app.post("/constraints", tags=["constraints"], status_code=201)
def add_constraint(payload: ConstraintCreate):
    state = _state()
    cid = state.nextIds.uid("constraint")
    con = Constraint(id=cid, **payload.model_dump())
    state.constraints.append(con)
    _save()
    return con


@app.put("/constraints/{constraint_id}", tags=["constraints"])
def update_constraint(constraint_id: int, payload: ConstraintCreate):
    state = _state()
    idx = next((i for i, c in enumerate(state.constraints) if c.id == constraint_id), None)
    if idx is None:
        raise HTTPException(404)
    state.constraints[idx] = Constraint(id=constraint_id, **payload.model_dump())
    _save()
    return state.constraints[idx]


@app.delete("/constraints/{constraint_id}", tags=["constraints"])
def delete_constraint(constraint_id: int):
    state = _state()
    if constraint_id <= 4:
        raise HTTPException(403, "Built-in school-wide constraints cannot be deleted.")
    if not any(c.id == constraint_id for c in state.constraints):
        raise HTTPException(404)
    state.constraints = [c for c in state.constraints if c.id != constraint_id]
    _save()
    return {"deleted": constraint_id}


# ---------------------------------------------------------------------------
# Schedule  /schedule
# ---------------------------------------------------------------------------

@app.get("/schedule", tags=["schedule"])
def get_schedule(
    teacher_id: Optional[int] = None,
    section_id: Optional[int] = None,
    term: Optional[int] = None,
):
    entries = list(_state().schedule.values())
    if teacher_id is not None:
        entries = [e for e in entries if e.teacherId == teacher_id]
    if section_id is not None:
        entries = [e for e in entries if e.sectionId == section_id]
    if term is not None:
        entries = [e for e in entries if e.term == term]
    return entries


@app.post("/schedule/assign", tags=["schedule"], status_code=201)
def assign_slot(payload: ScheduleEntryCreate):
    """
    Assign one (or two) subjects to a time slot.
    Pass subject2/sectionId2 to also create a second entry in the same slot.
    """
    state = _state()
    issues = scheduler.check_slot_conflicts(
        state,
        payload.teacherId,
        payload.day,
        payload.period,
        payload.roomId,
        payload.sectionId,
    )
    # Warn but allow (caller decides via force=True query param)
    key = ScheduleEntry.make_key(payload.teacherId, payload.day, payload.period)
    entry = ScheduleEntry(
        key=key,
        teacherId=payload.teacherId,
        subject=payload.subject,
        day=payload.day,
        period=payload.period,
        roomId=payload.roomId,
        sectionId=payload.sectionId,
        term=payload.term,
    )
    state.schedule[key] = entry
    created = [entry]

    if payload.subject2:
        key2 = ScheduleEntry.make_key(payload.teacherId, payload.day, payload.period, is_subject2=True)
        entry2 = ScheduleEntry(
            key=key2,
            teacherId=payload.teacherId,
            subject=payload.subject2,
            day=payload.day,
            period=payload.period,
            roomId=payload.roomId,
            sectionId=payload.sectionId2 or payload.sectionId,
            term=payload.term,
            isSubject2=True,
        )
        state.schedule[key2] = entry2
        created.append(entry2)

    _save()
    return {"created": created, "warnings": issues.issues}


@app.delete("/schedule/{entry_key:path}", tags=["schedule"])
def delete_slot(entry_key: str):
    state = _state()
    if entry_key not in state.schedule:
        raise HTTPException(404, f"No schedule entry with key '{entry_key}'")
    del state.schedule[entry_key]
    _save()
    return {"deleted": entry_key}


@app.get("/schedule/check", tags=["schedule"], response_model=SlotCheckResult)
def check_slot(
    teacher_id: int,
    day: str,
    period: str,
    room_id: Optional[int] = None,
    section_id: Optional[int] = None,
):
    if period not in TEACH_PERIODS:
        raise HTTPException(400, f"'{period}' is not a valid teaching period.")
    return scheduler.check_slot_conflicts(
        _state(), teacher_id, day, period, room_id, section_id
    )


# ---------------------------------------------------------------------------
# Conflicts  /conflicts
# ---------------------------------------------------------------------------

@app.get("/conflicts", tags=["conflicts"], response_model=list[ConflictItem])
def list_conflicts():
    return scheduler.get_conflicts(_state())


@app.get("/conflicts/count", tags=["conflicts"])
def conflict_count():
    return {"count": len(scheduler.get_conflicts(_state()))}


# ---------------------------------------------------------------------------
# Auto-scheduler  /auto-schedule
# ---------------------------------------------------------------------------

@app.post("/auto-schedule", tags=["auto-schedule"], response_model=AutoScheduleResult)
def auto_schedule(
    global_target: int = Query(28, ge=1, le=40),
    strategy: str = Query("spread", pattern="^(spread|compact)$"),
    clear_first: bool = Query(True),
):
    """
    Automatically fill the timetable for the current term.
    Runs the paired-teachers pre-pass then per-teacher block assignment.
    """
    state = _state()
    if not state.teachers:
        raise HTTPException(400, "No teachers configured. Add teachers before running auto-schedule.")
    result = scheduler.run_auto_schedule(state, global_target, strategy, clear_first)
    _save()
    return result


# ---------------------------------------------------------------------------
# Term management
# ---------------------------------------------------------------------------

@app.get("/term", tags=["term"])
def get_current_term():
    return {"currentTerm": _state().currentTerm}


@app.put("/term/{term}", tags=["term"])
def set_current_term(term: int):
    if term not in (1, 2, 3):
        raise HTTPException(400, "Term must be 1, 2, or 3.")
    state = _state()
    state.currentTerm = term
    # Back-fill any untagged entries with the new current term
    for e in state.schedule.values():
        if not e.term:
            e.term = term
    _save()
    return {"currentTerm": term}


# ---------------------------------------------------------------------------
# Term tracker  /term-tracker
# ---------------------------------------------------------------------------

@app.get("/term-tracker", tags=["term"])
def term_tracker(
    term: int = Query(1, ge=1, le=3),
    type_filter: str = Query("all"),
):
    """
    Return progress (scheduled vs required hours) for every subject in a given term.
    Mirrors the JS Term Tracker page logic.
    """
    state = _state()
    subjects = state.subjects
    if type_filter != "all":
        subjects = [s for s in subjects if s.type == type_filter]

    rows = []
    for s in subjects:
        req = s.termHrs[term - 1] if len(s.termHrs) >= term else 0
        sched = state.scheduled_hrs_for_subject_by_term(s.name, term)
        rows.append({
            "id": s.id,
            "name": s.name,
            "code": s.code,
            "type": s.type,
            "grade": s.grade,
            "required": req,
            "scheduled": sched,
            "remaining": max(req - sched, 0),
            "pct": min(round((sched / max(req, 1)) * 100), 100),
        })

    total_req = sum(r["required"] for r in rows)
    total_sched = sum(r["scheduled"] for r in rows)
    return {
        "term": term,
        "totalRequired": total_req,
        "totalScheduled": total_sched,
        "totalRemaining": max(total_req - total_sched, 0),
        "pct": min(round((total_sched / max(total_req, 1)) * 100), 100),
        "subjects": rows,
    }


# ---------------------------------------------------------------------------
# CSV import helpers  /import/*
# ---------------------------------------------------------------------------

@app.post("/import/teachers", tags=["import"])
def import_teachers_csv(rows: list[dict]):
    """
    Batch-import teachers from pre-parsed CSV rows.
    Expected keys per row: name, subject, subject2, dept, empId, maxHrs,
                           role, clusterName, hrsPerDay, blockSize
    """
    state = _state()
    imported, skipped, notes = 0, 0, []
    for row in rows:
        name = (row.get("name") or "").strip()
        subj = (row.get("subject") or "").strip()
        if not name or not subj:
            skipped += 1
            continue
        if any(t.name.lower() == name.lower() for t in state.teachers):
            notes.append(f'"{name}" already exists — skipped')
            skipped += 1
            continue
        cluster_name = (row.get("clusterName") or "").strip()
        cluster_id = None
        if cluster_name:
            cl = next((c for c in state.clusters if c.name.lower() == cluster_name.lower()), None)
            if cl:
                cluster_id = cl.id
            else:
                notes.append(f'Cluster "{cluster_name}" not found for "{name}" — added without cluster')
        from models import Teacher
        from constants import ADMIN_ROLES, SCHOOL_MAX_HRS_REGULAR, SCHOOL_HRS_PER_DAY, SCHOOL_BLOCK_SIZE
        role_raw = (row.get("role") or "None").strip()
        role = next((r for r in ADMIN_ROLES if r.lower() == role_raw.lower()), "None")
        teacher = Teacher(
            id=state.nextIds.uid("teacher"),
            name=name,
            subject=subj,
            subject2=row.get("subject2") or None,
            dept=row.get("dept") or "",
            empId=row.get("empId") or "",
            maxHrs=int(row.get("maxHrs") or SCHOOL_MAX_HRS_REGULAR),
            role=role,
            clusterId=cluster_id,
            hrsPerDay=int(row.get("hrsPerDay") or SCHOOL_HRS_PER_DAY),
            blockSize=int(row.get("blockSize") or SCHOOL_BLOCK_SIZE),
        )
        state.teachers.append(teacher)
        imported += 1
    state.teachers.sort(key=lambda t: t.name)
    _save()
    return {"imported": imported, "skipped": skipped, "notes": notes}


@app.post("/import/sections", tags=["import"])
def import_sections_csv(rows: list[dict]):
    """
    Batch-import sections.
    Expected keys: name, grade, students, roomCode, clusterName
    """
    state = _state()
    imported, skipped, notes = 0, 0, []
    from models import Section
    for row in rows:
        name = (row.get("name") or "").strip()
        grade = (row.get("grade") or "Grade 11").strip()
        if not grade.lower().startswith("grade"):
            num = "".join(c for c in grade if c.isdigit())
            grade = f"Grade {num}" if num else "Grade 11"
        if not name:
            skipped += 1
            continue
        if any(s.name.lower() == name.lower() and s.grade == grade for s in state.sections):
            notes.append(f'"{name}" {grade} already exists — skipped')
            skipped += 1
            continue
        cluster_id = None
        cn = (row.get("clusterName") or "").strip()
        if cn:
            cl = next((c for c in state.clusters if c.name.lower() == cn.lower()), None)
            if cl:
                cluster_id = cl.id
            else:
                notes.append(f'Cluster "{cn}" not found for "{name}" — added without cluster')
        sec = Section(
            id=state.nextIds.uid("section"),
            name=name,
            grade=grade,
            students=int(row.get("students") or 40),
            roomCode=row.get("roomCode") or "",
            clusterId=cluster_id,
        )
        state.sections.append(sec)
        if cluster_id:
            cl = state.get_cluster(cluster_id)
            if cl and sec.id not in cl.sectionIds:
                cl.sectionIds.append(sec.id)
        imported += 1
    _save()
    return {"imported": imported, "skipped": skipped, "notes": notes}


# ---------------------------------------------------------------------------
# Statistics  /stats
# ---------------------------------------------------------------------------

@app.get("/stats", tags=["meta"])
def get_stats():
    state = _state()
    entries = list(state.schedule.values())
    total_role_credits = sum(t.role_credit() for t in state.teachers)
    return {
        "teachersTotal": len(state.teachers),
        "teachersScheduled": len({e.teacherId for e in entries}),
        "sectionsTotal": len(state.sections),
        "sectionsScheduled": len({e.sectionId for e in entries if e.sectionId}),
        "totalSlots": len(entries),
        "totalRoleCredits": total_role_credits,
        "totalEffective": len(entries) + total_role_credits,
        "conflictCount": len(scheduler.get_conflicts(state)),
        "currentTerm": state.currentTerm,
    }
