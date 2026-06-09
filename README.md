# MKO Tour de Flux Scheduler

Small OR-Tools CP-SAT scheduler for assigning student groups to lab tours.

## What It Does

The scheduler builds a timeslot plan where:

- every group visits `Thor` exactly once
- `CS` visits take two consecutive timeslots
- up to 3 groups can start `CS` in the same slot
- no `CS` tour may start in the slot immediately after a `CS` start
- `CS` is forced to 5 group visits by default
- `Phi` can host at most one group per timeslot
- empty slots are heavily penalized
- multiple groups visiting the same lab at the same time are penalized

The result is printed to the console and written to an Excel workbook.

## Usage

```powershell
python schedule_labs.py
```

Common options:

```powershell
python schedule_labs.py --groups 10 --slots 6
python schedule_labs.py --cs-visits 5 --cs-start-capacity 3
python schedule_labs.py --xlsx lab_schedule.xlsx
python schedule_labs.py --quiet
```

## Requirements

Install the Python dependencies in your environment:

```powershell
pip install ortools openpyxl
```

## Output

By default, the script writes:

```text
lab_schedule.xlsx
```

The workbook contains a schedule sheet and a lab totals sheet.
