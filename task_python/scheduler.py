# scheduler.py — TASK (Teacher Advanced Scheduling Key)
# Business logic: conflict detection, slot validation, and auto-scheduler.
# Ported 1-to-1 from the JavaScript conflict engine and runAutoSchedule().

from __future__ import annotations

import random
from typing import Optional

from constants import (
    DAYS,
    PERIODS,
    SECTION_WEEKLY_CAP,
    SCHOOL_MAX_HRS_REGULAR,
    TEACH_PERIODS,
)
from models import (
    AppState,
    AutoScheduleResult,
    ConflictItem,
    Constraint,
    PairedTeacher,
    ScheduleEntry,
    SlotCheckResult,
    Teacher,
)


# ============================================================
# CONFLICT ENGINE
# ============================================================

def get_conflicts(state: AppState) -> list[ConflictItem]:
    """
    Return all active scheduling conflicts.
    Mirrors the JS getConflicts() function exactly.
    """
    conflicts: list[ConflictItem] = []
    entries = list(state.schedule.values())

    # ── Double-booking checks ────────────────────────────────────────────────
    seen_pairs: set[frozenset[str]] = set()
    for i, e in enumerate(entries):
        for f in entries[i + 1:]:
            pair_key = frozenset([e.key, f.key])
            if pair_key in seen_pairs:
                continue

            # Same teacher, same slot
            if (
                e.teacherId == f.teacherId
                and e.day == f.day
                and e.period == f.period
            ):
                seen_pairs.add(pair_key)
                t = state.get_teacher(e.teacherId)
                conflicts.append(ConflictItem(
                    type="double_teacher",
                    msg=f"{t.name if t else '?'} double-booked on {e.day}, {e.period}",
                    a_key=e.key,
                    b_key=f.key,
                ))

            # Same room, same slot
            if (
                e.roomId and f.roomId
                and e.roomId == f.roomId
                and e.day == f.day
                and e.period == f.period
            ):
                seen_pairs.add(pair_key)
                r = state.get_room(e.roomId)
                conflicts.append(ConflictItem(
                    type="double_room",
                    msg=f"{r.name if r else '?'} double-booked on {e.day}, {e.period}",
                    a_key=e.key,
                    b_key=f.key,
                ))

            # Same section, same slot
            if (
                e.sectionId and f.sectionId
                and e.sectionId == f.sectionId
                and e.day == f.day
                and e.period == f.period
            ):
                seen_pairs.add(pair_key)
                sec = state.get_section(e.sectionId)
                conflicts.append(ConflictItem(
                    type="double_section",
                    msg=f"{sec.name if sec else '?'} double-booked on {e.day}, {e.period}",
                    a_key=e.key,
                    b_key=f.key,
                ))

    # ── Subject taught by multiple teachers per section ──────────────────────
    if state.subjects:
        for section in state.sections:
            for subj in state.subjects:
                expected = f"{section.grade} {subj.name}".strip() if section.grade else subj.name
                matching = [e for e in entries if e.sectionId == section.id and e.subject == expected]
                if not matching:
                    continue
                teacher_ids = {e.teacherId for e in matching}
                if len(teacher_ids) > 1:
                    names = ", ".join(
                        state.get_teacher(tid).name if state.get_teacher(tid) else "?"
                        for tid in teacher_ids
                    )
                    type_label = {"core_special": "Core Special", "elective": "Elective"}.get(
                        subj.type, "Core"
                    )
                    conflicts.append(ConflictItem(
                        type="subject_multi_teacher",
                        msg=(
                            f'{section.name} ({section.grade}) has {type_label} subject '
                            f'"{subj.name}" taught by multiple teachers: {names} '
                            f"— should be exactly one"
                        ),
                        a_key=matching[0].key,
                    ))

    # ── Constraint violations ────────────────────────────────────────────────
    for con in state.constraints:
        affected = (
            [t.id for t in state.teachers]
            if con.teacherId == "ALL"
            else ([] if con.teacherId == "PAIR" else [con.teacherId])
        )
        for tid in affected:
            teacher = state.get_teacher(tid)  # type: ignore[arg-type]

            if con.type == "unavailable":
                for e in entries:
                    if e.teacherId == tid and e.day == con.day and e.period == con.period:
                        conflicts.append(ConflictItem(
                            type="unavailable",
                            msg=f"{teacher.name if teacher else '?'} unavailable on {con.day}, {con.period}",
                            a_key=e.key,
                        ))

            elif con.type == "max_per_day":
                for day in DAYS:
                    cnt = sum(1 for e in entries if e.teacherId == tid and e.day == day)
                    if cnt > (con.max or 0):
                        conflicts.append(ConflictItem(
                            type="max_per_day",
                            msg=f"{teacher.name if teacher else '?'} exceeds max {con.max} classes on {day}",
                            teacherId=tid,
                            day=day,
                        ))

            elif con.type == "no_consecutive":
                for day in DAYS:
                    day_entries = [e for e in entries if e.teacherId == tid and e.day == day]
                    idxs = sorted(PERIODS.index(e.period) for e in day_entries)
                    for i in range(len(idxs) - 1):
                        if idxs[i + 1] == idxs[i] + 1:
                            conflicts.append(ConflictItem(
                                type="consecutive",
                                msg=f"{teacher.name if teacher else '?'} has back-to-back on {day}",
                                teacherId=tid,
                                day=day,
                            ))
                            break

            elif con.type == "max_per_week":
                cnt = sum(1 for e in entries if e.teacherId == tid)
                credit = teacher.role_credit() if teacher else 0
                if cnt + credit > (con.max or 0):
                    conflicts.append(ConflictItem(
                        type="max_per_week",
                        msg=f"{teacher.name if teacher else '?'} exceeds max {con.max} classes/week",
                        teacherId=tid,
                    ))

            elif con.type == "blocked_section" and con.sectionId:
                sec = state.get_section(con.sectionId)
                for e in entries:
                    if e.teacherId == tid and e.sectionId == con.sectionId:
                        conflicts.append(ConflictItem(
                            type="blocked_section",
                            msg=(
                                f"{teacher.name if teacher else '?'} is not allowed to teach "
                                f"{sec.name if sec else '?'} ({sec.grade if sec else ''})"
                            ),
                            a_key=e.key,
                        ))

    return conflicts


def conflict_keys(state: AppState) -> set[str]:
    """Return the set of schedule entry keys that are part of a conflict."""
    keys: set[str] = set()
    for c in get_conflicts(state):
        if c.a_key:
            keys.add(c.a_key)
        if c.b_key:
            keys.add(c.b_key)
    return keys


# ============================================================
# SLOT VALIDATION
# ============================================================

def check_slot_conflicts(
    state: AppState,
    teacher_id: int,
    day: str,
    period: str,
    room_id: Optional[int],
    section_id: Optional[int],
    skip_key: Optional[str] = None,
) -> SlotCheckResult:
    """
    Return all constraint/collision issues for a proposed slot assignment.
    Mirrors JS checkSlotConflicts().
    """
    issues: list[str] = []
    entries = [e for e in state.schedule.values() if e.key != skip_key]

    # Teacher already has a class this slot
    if any(e.teacherId == teacher_id and e.day == day and e.period == period for e in entries):
        issues.append("Teacher already has a class this slot")

    # Room occupied
    if room_id and any(e.roomId == room_id and e.day == day and e.period == period for e in entries):
        issues.append("Room is occupied this slot")

    # Section already has a class
    if section_id and any(e.sectionId == section_id and e.day == day and e.period == period for e in entries):
        issues.append("Section already has a class this slot")

    # Constraint checks
    for con in state.constraints:
        applies = con.teacherId == "ALL" or con.teacherId == teacher_id
        if not applies:
            continue

        if (
            con.type == "unavailable"
            and con.teacherId == teacher_id
            and con.day == day
            and con.period == period
        ):
            issues.append("Teacher marked unavailable this slot")

        elif con.type == "max_per_day":
            cnt = sum(1 for e in entries if e.teacherId == teacher_id and e.day == day)
            if cnt >= (con.max or 0):
                issues.append(f"Max {con.max} classes/day limit reached")

        elif con.type == "max_per_week":
            teacher = state.get_teacher(teacher_id)
            credit = teacher.role_credit() if teacher else 0
            cnt = sum(1 for e in entries if e.teacherId == teacher_id)
            if cnt + credit >= (con.max or 0):
                issues.append(f"Max {con.max} classes/week limit reached")

        elif con.type == "no_consecutive":
            pi = PERIODS.index(period)
            before = any(
                e.teacherId == teacher_id
                and e.day == day
                and PERIODS.index(e.period) == pi - 1
                for e in entries
            )
            after = any(
                e.teacherId == teacher_id
                and e.day == day
                and PERIODS.index(e.period) == pi + 1
                for e in entries
            )
            if before or after:
                issues.append("Would create back-to-back classes")

        elif con.type == "blocked_section" and con.sectionId and section_id:
            if con.sectionId == section_id:
                teacher = state.get_teacher(teacher_id)
                sec = state.get_section(section_id)
                issues.append(
                    f"{teacher.name if teacher else '?'} is not allowed to teach "
                    f"{sec.name if sec else '?'} ({sec.grade if sec else ''})"
                )

    return SlotCheckResult(available=len(issues) == 0, issues=issues)


# ============================================================
# AUTO-SCHEDULER
# ============================================================

def run_auto_schedule(
    state: AppState,
    global_target: int = 28,
    strategy: str = "spread",  # "spread" | "compact"
    clear_first: bool = True,
) -> AutoScheduleResult:
    """
    Automatically fill the schedule for the current term.
    Mirrors JS runAutoSchedule() including the paired-teachers pre-pass.

    strategy:
      "spread" — shuffle sections/days for even distribution
      "compact" — fill mornings first (preserve original order)
    """
    # ── Optionally clear existing slots for this term ─────────────────────────
    if clear_first:
        keys_to_remove = [
            k for k, e in state.schedule.items() if e.term == state.currentTerm
        ]
        for k in keys_to_remove:
            del state.schedule[k]

    added = 0
    skipped = 0
    report: list[dict] = []

    def shuffle(lst: list) -> list:
        if strategy == "spread":
            return random.sample(lst, len(lst))
        return list(lst)

    def teacher_weekly_total(tid: int) -> int:
        return sum(1 for e in state.schedule.values() if e.teacherId == tid)

    def section_capacity_left(sec_id: int) -> int:
        used = sum(1 for e in state.schedule.values() if e.sectionId == sec_id)
        return SECTION_WEEKLY_CAP - used

    def find_free_block(tid: int, day: str, hrs: int, sec_id: int, room_id: Optional[int]) -> Optional[list[str]]:
        """Find the first consecutive block of `hrs` free periods for this teacher/section."""
        for start in range(len(TEACH_PERIODS) - hrs + 1):
            periods = TEACH_PERIODS[start: start + hrs]
            teacher_free = all(
                f"{tid}|{day}|{p}" not in state.schedule for p in periods
            )
            if not teacher_free:
                continue
            no_conflicts = all(
                check_slot_conflicts(state, tid, day, p, room_id, sec_id).available
                for p in periods
            )
            if no_conflicts:
                return periods
        return None

    def place_hours(tid: int, day: str, sec_id: int, subj_name: str, periods: list[str]) -> None:
        nonlocal added
        sec = state.get_section(sec_id)
        grade_prefix = f"{sec.grade} " if sec and sec.grade else ""
        subj_full = f"{grade_prefix}{subj_name}".strip()

        t_idx = next((i for i, t in enumerate(state.teachers) if t.id == tid), 0)
        room_id: Optional[int] = None
        if state.rooms:
            room_id = state.rooms[t_idx % len(state.rooms)].id

        for period in periods:
            key = ScheduleEntry.make_key(tid, day, period)
            state.schedule[key] = ScheduleEntry(
                key=key,
                teacherId=tid,
                subject=subj_full,
                day=day,
                period=period,
                roomId=room_id,
                sectionId=sec_id,
                term=state.currentTerm,
                isFridayCompensation=False,
                isSubject2=False,
            )
            added += 1

    # ────────────────────────────────────────────────────────────────────────
    # PRE-PASS: PAIRED TEACHERS (Grade 11 alternating pairs)
    # ────────────────────────────────────────────────────────────────────────
    pair_claimed_sections: set[int] = set()
    pt_report: list[dict] = []

    for ptc in [c for c in state.constraints if c.type == "paired_teachers"]:
        pairs = [p for p in ptc.pairs if p.teacher1Id and p.teacher2Id]
        if not pairs:
            continue

        grade11_sections = shuffle([
            s for s in state.sections
            if s.grade == "Grade 11" and s.id not in pair_claimed_sections
        ])

        # Remaining per-teacher capacity for this pairing
        teacher_cap: dict[int, int] = {}
        for p in pairs:
            for tid in (p.teacher1Id, p.teacher2Id):
                if tid not in teacher_cap:
                    teacher = state.get_teacher(tid)
                    req = teacher.maxHrs if teacher else SCHOOL_MAX_HRS_REGULAR
                    credit = teacher.role_credit() if teacher else 0
                    cap = min(global_target, req - credit) - teacher_weekly_total(tid)
                    teacher_cap[tid] = max(cap, 0)

        pair_sections: list[list] = [[] for _ in pairs]

        # Round-robin distribution across pairs
        sec_idx = 0
        any_assigned = True
        while sec_idx < len(grade11_sections) and any_assigned:
            any_assigned = False
            for pi, p in enumerate(pairs):
                if sec_idx >= len(grade11_sections):
                    break
                if teacher_cap.get(p.teacher1Id, 0) >= 4 and teacher_cap.get(p.teacher2Id, 0) >= 4:
                    sec = grade11_sections[sec_idx]
                    pair_sections[pi].append(sec)
                    pair_claimed_sections.add(sec.id)
                    teacher_cap[p.teacher1Id] -= 4
                    teacher_cap[p.teacher2Id] -= 4
                    sec_idx += 1
                    any_assigned = True

        # Place assigned sections: Teacher A on Mon+Wed, Teacher B on Tue+Thu
        for pi, p in enumerate(pairs):
            for sec in pair_sections[pi]:
                if section_capacity_left(sec.id) < 4:
                    continue
                for day in ("Monday", "Wednesday"):
                    already = any(
                        e.teacherId == p.teacher1Id and e.day == day and e.sectionId == sec.id
                        for e in state.schedule.values()
                    )
                    if already:
                        continue
                    periods_block = find_free_block(p.teacher1Id, day, 2, sec.id, None)
                    if periods_block:
                        place_hours(p.teacher1Id, day, sec.id, p.subject1, periods_block)

                for day in ("Tuesday", "Thursday"):
                    already = any(
                        e.teacherId == p.teacher2Id and e.day == day and e.sectionId == sec.id
                        for e in state.schedule.values()
                    )
                    if already:
                        continue
                    periods_block = find_free_block(p.teacher2Id, day, 2, sec.id, None)
                    if periods_block:
                        place_hours(p.teacher2Id, day, sec.id, p.subject2, periods_block)

            t1 = state.get_teacher(p.teacher1Id)
            t2 = state.get_teacher(p.teacher2Id)
            t1_hrs = teacher_weekly_total(p.teacher1Id)
            t2_hrs = teacher_weekly_total(p.teacher2Id)
            t1_target = min(global_target, (t1.maxHrs if t1 else SCHOOL_MAX_HRS_REGULAR) - (t1.role_credit() if t1 else 0))
            t2_target = min(global_target, (t2.maxHrs if t2 else SCHOOL_MAX_HRS_REGULAR) - (t2.role_credit() if t2 else 0))
            pt_report.append({
                "label": p.label,
                "t1Name": t1.name if t1 else "?",
                "t2Name": t2.name if t2 else "?",
                "sectionsAssigned": len(pair_sections[pi]),
                "t1Hrs": t1_hrs,
                "t2Hrs": t2_hrs,
                "t1Target": t1_target,
                "t2Target": t2_target,
                "t1Diff": t1_hrs - t1_target,
                "t2Diff": t2_hrs - t2_target,
            })

    # ────────────────────────────────────────────────────────────────────────
    # MAIN PASS: per-teacher scheduling
    # ────────────────────────────────────────────────────────────────────────
    # Collect IDs of teachers already fully handled by paired-teachers pre-pass
    paired_teacher_ids: set[int] = set()
    for ptc in [c for c in state.constraints if c.type == "paired_teachers"]:
        for p in ptc.pairs:
            paired_teacher_ids.add(p.teacher1Id)
            paired_teacher_ids.add(p.teacher2Id)

    for teacher in state.teachers:
        credit = teacher.role_credit()
        already_scheduled = teacher_weekly_total(teacher.id)
        effective = already_scheduled + credit
        required = teacher.maxHrs
        target = min(global_target, required - credit)
        remaining = target - already_scheduled

        is_paired = teacher.id in paired_teacher_ids

        # Determine candidate sections (prefer assigned cluster)
        def candidate_sections(use_cluster_id: Optional[int]) -> list:
            if use_cluster_id:
                cluster = state.get_cluster(use_cluster_id)
                if cluster and cluster.sectionIds:
                    cluster_secs = [s for s in state.sections if s.id in cluster.sectionIds]
                    if cluster_secs:
                        return shuffle(cluster_secs)
            return shuffle(list(state.sections))

        # Determine subject name for a section (prepend grade label)
        def make_subject_label(t: Teacher, sec, use_subject2: bool = False) -> str:
            subj = t.subject2 if use_subject2 and t.subject2 else t.subject
            grade_prefix = f"{sec.grade} " if sec and sec.grade else ""
            return f"{grade_prefix}{subj}".strip()

        # Block-sized assignment on Mon–Thu, Friday as compensation
        block_size = teacher.blockSize or 2
        hrs_per_day = teacher.hrsPerDay or 6

        if remaining <= 0:
            report.append({
                "name": teacher.name,
                "required": required,
                "effective": effective,
                "diff": 0,
                "buffer": False,
                "blockSize": block_size,
                "hrsPerDay": hrs_per_day,
                "pairedExcluded": is_paired,
            })
            continue

        slots_added_this_teacher = 0

        for day in shuffle(["Monday", "Tuesday", "Wednesday", "Thursday"]):
            if slots_added_this_teacher >= remaining:
                break
            today_count = sum(
                1 for e in state.schedule.values() if e.teacherId == teacher.id and e.day == day
            )
            day_limit = min(hrs_per_day, required - credit - already_scheduled - slots_added_this_teacher)
            if today_count >= day_limit:
                continue

            secs = candidate_sections(teacher.clusterId)
            for sec in secs:
                if slots_added_this_teacher >= remaining:
                    break
                if section_capacity_left(sec.id) < block_size:
                    continue
                # Skip sections already given block today
                already_today = any(
                    e.teacherId == teacher.id and e.day == day and e.sectionId == sec.id
                    for e in state.schedule.values()
                )
                if already_today:
                    continue

                avail_slots = day_limit - today_count - slots_added_this_teacher
                actual_block = min(block_size, avail_slots)
                if actual_block <= 0:
                    continue

                periods_block = find_free_block(teacher.id, day, actual_block, sec.id, None)
                if not periods_block:
                    continue

                subj_label = make_subject_label(teacher, sec)
                place_hours(teacher.id, day, sec.id, subj_label, periods_block)
                slots_added_this_teacher += len(periods_block)
                today_count += len(periods_block)

        # Friday compensation for any remaining deficit
        still_needed = remaining - slots_added_this_teacher
        if still_needed > 0:
            secs = candidate_sections(teacher.clusterId)
            for sec in secs:
                if still_needed <= 0:
                    break
                if section_capacity_left(sec.id) < 1:
                    continue
                for period in TEACH_PERIODS:
                    if still_needed <= 0:
                        break
                    check = check_slot_conflicts(state, teacher.id, "Friday", period, None, sec.id)
                    if check.available:
                        key = ScheduleEntry.make_key(teacher.id, "Friday", period)
                        subj_label = make_subject_label(teacher, sec)
                        state.schedule[key] = ScheduleEntry(
                            key=key,
                            teacherId=teacher.id,
                            subject=subj_label,
                            day="Friday",
                            period=period,
                            roomId=None,
                            sectionId=sec.id,
                            term=state.currentTerm,
                            isFridayCompensation=True,
                            isSubject2=False,
                        )
                        added += 1
                        slots_added_this_teacher += 1
                        still_needed -= 1

        final_scheduled = teacher_weekly_total(teacher.id)
        final_effective = final_scheduled + credit
        diff = required - final_effective

        report.append({
            "name": teacher.name,
            "required": required,
            "effective": final_effective,
            "diff": diff,
            "buffer": still_needed <= 2,
            "blockSize": block_size,
            "hrsPerDay": hrs_per_day,
            "pairedExcluded": is_paired,
        })

    if pt_report:
        report = pt_report + report

    conflicts_remaining = len(get_conflicts(state))
    return AutoScheduleResult(
        added=added,
        skipped=skipped,
        conflicts_remaining=conflicts_remaining,
        report=report,
    )
