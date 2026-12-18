"""The injury chip shows a player's real status, never his fantasy slot.

User, 2026-12-17: Sergachev wore a red IR chip in Players search while he was playing that night. Another manager had
left him in an IR spot after he came back; ESPN's status was healthy. The chip read the IR slot as an injury.
"""
import json
import shutil
import subprocess

import pytest

from test_matchup_after_game import _js

node = pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")


def chip(p):
    src = _js(["esc", "injLabel", "injShort", "injChip"], ["INJ_TXT"])
    r = subprocess.run(["node", "-e", src + "\nvar ALL={};process.stdout.write(JSON.stringify(injChip(" + json.dumps(p) + ")));"],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


@node
def test_healthy_player_in_an_ir_spot_gets_no_chip():
    assert chip({"id": 1, "inj": "ACTIVE", "slot": "IR"}) == ""


@node
@pytest.mark.parametrize("inj,word", [("INJURY_RESERVE", "IR"), ("OUT", "OUT"), ("DAY_TO_DAY", "DTD")])
def test_injured_player_still_gets_his_chip(inj, word):
    assert ">" + word + "<" in chip({"id": 1, "inj": inj, "slot": "IR"})
