"""Expand/collapse must stay on the one engine (xpRun in web/app.js), 2026-11-30.

The old version kept a collapsing row's reasons drawn underneath (position:absolute + fade) while the rows below slid up
over them: the user saw the text overlap for a moment on every close. These checks keep that pattern from coming back."""
import re, unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
JS = (WEB / "app.js").read_text(encoding="utf-8")
CSS = (WEB / "app.css").read_text(encoding="utf-8")


class ExpandEngine(unittest.TestCase):
    def test_all_toggles_use_the_engine(self):
        for fn in ("cardToggle", "rxToggle", "dtToggle"):
            body = JS[JS.index("function " + fn + "("):]
            body = body[:body.index("\n}\n")]
            self.assertIn("xpRun(", body, fn)

    def test_no_content_left_under_sliding_rows(self):
        self.assertNotRegex(CSS, r"\.rx\.closing|\.card\.closing>\.cbody|\.rx\.opening|\.card\.opening>\.cbody")

    def test_engine_transitions_are_not_overridden(self):
        # an !important transition on a piece the engine animates would cancel its inline transition
        for sel in (r"\.rx", r"\.card>\.cbody", r"\.cin"):
            for m in re.finditer(r"(?:^|\})\s*" + sel + r"\{([^}]*)\}", CSS):
                self.assertNotRegex(m.group(1), r"transition:[^;]*!important", sel)

    def test_details_open_through_the_engine(self):
        self.assertIn("dtToggle(dsm.parentNode)", JS)


if __name__ == "__main__":
    unittest.main()
