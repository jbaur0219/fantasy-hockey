"""
WHERE A TEAM'S OWN MEMORY LIVES (plan_state.json, keep.json, history/).

The owner's team keeps these next to the code, as it always has (server.py links them onto the volume). A friend's team
in the same league is built by the same code with FH_STATE_DIR pointing at that team's own folder on the volume, so two
teams never share a plan, a Keep list or a move log. Shared league-wide caches (cache/, logos, game logs) stay shared.
"""
import os
from pathlib import Path

CODE = Path(__file__).resolve().parent


def state(name):
    """Path of one of this team's own state files or folders."""
    d = os.environ.get("FH_STATE_DIR")
    return (Path(d) if d else CODE) / name
