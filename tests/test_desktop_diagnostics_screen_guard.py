# SPDX-License-Identifier: GPL-3.0-or-later
"""The install-time panel inventory must not read panels on screens that are off."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "scripts"))

from desktop_diagnostics import panel_inventory  # noqa: E402


def test_inventory_guards_panels_on_hidden_screens():
    seen = {}

    def runner(command, **_):
        seen["script"] = command[-1]
        reply = [{"id": 158, "screen": 0, "edge": "top", "hiding": "none", "widgets": []},
                 {"id": 182, "screen": 1, "shown": False}]
        return subprocess.CompletedProcess(command, 0, json.dumps(reply), "")

    result = panel_inventory("qdbus6", runner)
    script = seen["script"]
    guard = script.index("s < screenCount")
    assert guard < script.index("p.location")
    assert guard < script.index("p.hiding")
    assert guard < script.index("p.widgets()")
    assert [p["id"] for p in result["panels"]] == [158, 182]
