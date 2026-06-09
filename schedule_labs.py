#!/usr/bin/env python3
"""Schedule lab visits for groups using OR-Tools CP-SAT.

Constraints:
- Every group must visit Thor exactly once.
- CS takes two consecutive slots when visited.
- CS can start up to 3 groups in the same slot, but no CS tour can start in the
  slot immediately after any CS tour starts.
- CS is forced to 5 visits by default.
- Phi can handle at most one group per timeslot.
- Groups try to visit as many distinct labs as possible.
- Empty timeslots are heavily penalized.
- Multiple groups visiting the same lab at the same time are penalized.
"""

import argparse
from datetime import datetime, timedelta

from ortools.sat.python import cp_model


LAB_NAMES = [
    "Thor",
    "CS",
    "Phi",
    "ES",
    "ECO",
    "EM",
    "SPS",
    "IC",
    "EPE",
]

DEFAULT_CS_VISITS = 5
DEFAULT_CS_START_CAPACITY = 5

def build_and_solve(
    num_groups: int,
    num_slots: int,
    verbose: bool = True,
    excel_output_path: str = "lab_schedule.xlsx",
    forced_cs_visits: int = DEFAULT_CS_VISITS,
    cs_start_capacity: int = DEFAULT_CS_START_CAPACITY,
):
    lab_names = LAB_NAMES
    thor_idx = lab_names.index("Thor")
    cs_idx = lab_names.index("CS")
    phi_idx = lab_names.index("Phi")

    if num_slots < 2:
        raise ValueError("At least 2 timeslots are required for CS visits.")
    if forced_cs_visits < 0:
        raise ValueError("forced_cs_visits must be non-negative.")
    if forced_cs_visits > num_groups:
        raise ValueError("forced_cs_visits cannot exceed the number of groups.")
    if cs_start_capacity < 1:
        raise ValueError("cs_start_capacity must be at least 1.")

    max_cs_visits = ((num_slots + 1) // 2) * cs_start_capacity
    if forced_cs_visits > max_cs_visits:
        raise ValueError(
            "Forced CS visits are infeasible: "
            f"{forced_cs_visits} requested, but at most {max_cs_visits} fit "
            f"with {num_slots} slots and CS start capacity {cs_start_capacity}."
        )

    model = cp_model.CpModel()

    x = {}
    open_slot = {}
    visit = {}
    start_cs = {}

    for g in range(num_groups):
        for t in range(num_slots):
            open_slot[g, t] = model.NewBoolVar(f"open_g{g}_t{t}")
            for l in range(len(lab_names)):
                x[g, t, l] = model.NewBoolVar(f"x_g{g}_t{t}_l{l}")
            model.Add(
                sum(x[g, t, l] for l in range(len(lab_names))) + open_slot[g, t] == 1
            )

        for t in range(num_slots - 1):
            start_cs[g, t] = model.NewBoolVar(f"start_cs_g{g}_t{t}")

        model.Add(sum(start_cs[g, t] for t in range(num_slots - 1)) <= 1)

        for t in range(num_slots):
            cs_starters_covering_slot = []
            if t < num_slots - 1:
                cs_starters_covering_slot.append(start_cs[g, t])
            if t > 0:
                cs_starters_covering_slot.append(start_cs[g, t - 1])
            model.Add(x[g, t, cs_idx] == sum(cs_starters_covering_slot))

        for l in range(len(lab_names)):
            visit[g, l] = model.NewBoolVar(f"visit_g{g}_l{l}")
            if l == cs_idx:
                model.Add(
                    visit[g, l] == sum(start_cs[g, t] for t in range(num_slots - 1))
                )
                model.Add(sum(x[g, t, l] for t in range(num_slots)) == 2 * visit[g, l])
            else:
                model.Add(sum(x[g, t, l] for t in range(num_slots)) == visit[g, l])

        model.Add(sum(x[g, t, thor_idx] for t in range(num_slots)) == 1)

    cs_start_active = {}
    for t in range(num_slots - 1):
        cs_start_count = sum(start_cs[g, t] for g in range(num_groups))
        cs_start_active[t] = model.NewBoolVar(f"cs_start_active_t{t}")
        model.Add(cs_start_count <= cs_start_capacity)
        model.Add(cs_start_count <= cs_start_capacity * cs_start_active[t])
        model.Add(cs_start_count >= cs_start_active[t])

    for t in range(num_slots - 2):
        model.Add(cs_start_active[t] + cs_start_active[t + 1] <= 1)

    for t in range(num_slots):
        model.Add(sum(x[g, t, phi_idx] for g in range(num_groups)) <= 1)

    lab_visits = {}
    for l in range(len(lab_names)):
        lab_visits[l] = model.NewIntVar(0, num_groups, f"lab_visits_l{l}")
        model.Add(lab_visits[l] == sum(visit[g, l] for g in range(num_groups)))

    model.Add(lab_visits[cs_idx] == forced_cs_visits)

    total_visits = sum(
        visit[g, l] for g in range(num_groups) for l in range(len(lab_names))
    )
    total_open = sum(
        open_slot[g, t] for g in range(num_groups) for t in range(num_slots)
    )

    group_concentration_penalty = 0
    for l in range(len(lab_names)):
        for t in range(num_slots):
            groups_at_lab_slot = sum(x[g, t, l] for g in range(num_groups))
            concentration_penalty = model.NewIntVar(0, num_groups, f"conc_l{l}_t{t}")
            model.Add(concentration_penalty >= groups_at_lab_slot - 1)
            group_concentration_penalty += concentration_penalty

    visit_reward = 1000
    open_slot_penalty = 100000
    concentration_penalty_weight = 10

    model.Maximize(
        total_visits * visit_reward
        - total_open * open_slot_penalty
        - group_concentration_penalty * concentration_penalty_weight
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 30
    solver.parameters.num_search_workers = 8
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("No feasible schedule found.")

    if verbose:
        print(f"Solved status: {solver.StatusName(status)}")
        print(f"Groups: {num_groups}, Timeslots: {num_slots}, Labs: {len(lab_names)}")
        print(f"Total distinct lab visits: {solver.Value(total_visits)}")
        print(f"Total empty slots: {solver.Value(total_open)}")
        print()

        print("CS tour start times:")
        for t in range(num_slots - 1):
            starters = [
                f"Group {g}" for g in range(num_groups) if solver.Value(start_cs[g, t])
            ]
            if starters:
                print(f"  Slot {t}: {', '.join(starters)}")
        print()

        for g in range(num_groups):
            print(f"Group {g} schedule:")
            for t in range(num_slots):
                assigned_lab = None
                for l in range(len(lab_names)):
                    if solver.Value(x[g, t, l]):
                        assigned_lab = lab_names[l]
                        break
                if assigned_lab is None:
                    assigned_lab = "FREE"
                print(f"  Slot {t}: {assigned_lab}")
            print()

        print("Lab visit totals:")
        for l in range(len(lab_names)):
            print(f"  {lab_names[l]}: {solver.Value(lab_visits[l])}")

    print(f"Solver status: {solver.StatusName(status)}")

    schedule_data = {
        "lab_names": lab_names,
        "schedule": [
            [
                next(
                    lab_names[l]
                    for l in range(len(lab_names))
                    if solver.Value(x[g, t, l])
                )
                if solver.Value(open_slot[g, t]) == 0
                else "FREE"
                for t in range(num_slots)
            ]
            for g in range(num_groups)
        ],
        "lab_totals": {
            lab_names[l]: solver.Value(lab_visits[l]) for l in range(len(lab_names))
        },
        "total_visits": solver.Value(total_visits),
        "total_open": solver.Value(total_open),
    }

    write_schedule_to_excel(
        schedule_data["schedule"],
        lab_names,
        schedule_data["lab_totals"],
        num_slots,
        output_path=excel_output_path,
    )

    return schedule_data


def generate_timeslot_labels(
    num_slots: int,
    start_hour: int = 10,
    start_minute: int = 0,
    slot_length_minutes: int = 15,
):
    labels = []
    current = datetime(2000, 1, 1, start_hour, start_minute)
    for _ in range(num_slots):
        end = current + timedelta(minutes=slot_length_minutes) 
        labels.append(
            f"{current.hour:02d}:{current.minute:02d}-{end.hour:02d}:{end.minute:02d}"
        )
        current = end + timedelta(minutes=5)  # Add a 5-minute buffer between slots
    return labels


def write_schedule_to_excel(
    schedule, lab_names, lab_totals, num_slots, output_path="lab_schedule.xlsx"
):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise ImportError(
            "openpyxl is required to write Excel output. "
            "Install it with 'pip install openpyxl'."
        ) from exc

    workbook = Workbook()
    ws = workbook.active
    ws.title = "Schedule"

    timeslot_labels = generate_timeslot_labels(num_slots)
    header = ["Supervisor", "Group"] + timeslot_labels
    for col_index, value in enumerate(header, start=1):
        cell = ws.cell(row=1, column=col_index, value=value)
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.fill = PatternFill(fill_type="solid", start_color="FFD966")

    colors = {
        "Thor": "E41A1C",  # Red
        "CS":   "377EB8",  # Blue
        "Phi":  "4DAF4A",  # Green
        "ES":   "984EA3",  # Purple
        "ECO":  "FF7F00",  # Orange
        "EM":   "FFFF33",  # Yellow
        "SPS":  "A65628",  # Brown
        "IC":   "F781BF",  # Pink
        "EPE":  "17BECF",  # Cyan
        "FREE": "FFFFFF",  # White
    }
    border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )

    for g, row in enumerate(schedule, start=2):
        ws.cell(row=g, column=1, value="")
        group_cell = ws.cell(row=g, column=2, value=f"Group {g - 1}")
        group_cell.alignment = Alignment(horizontal="center", vertical="center")
        group_cell.font = Font(bold=True)

        for t, lab in enumerate(row, start=3):
            cell = ws.cell(row=g, column=t, value=lab)
            cell.fill = PatternFill(
                fill_type="solid", start_color=colors.get(lab, "FFFFFF")
            )
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border

    for col_index in range(1, len(header) + 1):
        letter = get_column_letter(col_index)
        ws.column_dimensions[letter].width = 16 if col_index > 2 else 14

    totals_sheet = workbook.create_sheet(title="Lab Totals")
    totals_sheet.append(["Lab", "Visits"])
    for lab, visits in lab_totals.items():
        totals_sheet.append([lab, visits])
    for col_index in range(1, 3):
        letter = get_column_letter(col_index)
        totals_sheet.column_dimensions[letter].width = 16
    totals_sheet.cell(row=1, column=1).font = Font(bold=True)
    totals_sheet.cell(row=1, column=2).font = Font(bold=True)

    workbook.save(output_path)
    print(f"Excel schedule saved to {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build a lab schedule with OR-Tools CP-SAT."
    )
    parser.add_argument("--groups", type=int, default=10, help="Number of groups")
    parser.add_argument(
        "--slots", type=int, default=6, help="Number of timeslots per group"
    )
    parser.add_argument(
        "--cs-visits",
        type=int,
        default=DEFAULT_CS_VISITS,
        help="Exact number of groups that must visit CS",
    )
    parser.add_argument(
        "--cs-start-capacity",
        type=int,
        default=DEFAULT_CS_START_CAPACITY,
        help="Maximum number of CS tours that can start in the same slot",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress console output")
    parser.add_argument(
        "--xlsx", type=str, default="lab_schedule.xlsx", help="Excel output file path"
    )
    args = parser.parse_args()

    build_and_solve(
        args.groups,
        args.slots,
        verbose=not args.quiet,
        excel_output_path=args.xlsx,
        forced_cs_visits=args.cs_visits,
        cs_start_capacity=args.cs_start_capacity,
    )
