"""Contracts between the devices of this project (task-coordinator v3).

Types, data formats and function signatures only: no logic. Each device codes
against these files. A device that finds a contract wrong does not edit it:
it writes a request in docs/handoff/DEVICES.md ("Requests to the merger").

| File        | Implemented by                          | Used by                    |
|-------------|-----------------------------------------|----------------------------|
| schema.py   | D2 writes it (editor), D1 applies it    | D1, D2                     |
| simapi.py   | D1 (src/top/libs/simapi/)               | D2 (AI, checks), outsiders |
| routes.py   | D2 (src/top/libs/routes.py)             | D1 (routines from outside) |
| authdb.py   | D1 (src/top/libs/authdb.py)             | D2 (editor account editor) |
"""
