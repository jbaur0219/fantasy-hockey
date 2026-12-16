"""Every full page outside the app has a way back (user, 2026-12-10, Connect ESPN in the Home Screen app: "There is no
back button pages like this all need to have intuitive navigation"). The Home Screen app has no browser bar, so a page
without its own Back is a dead end."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import auth as A  # noqa: E402
import espn_link as E  # noqa: E402
import pagenav  # noqa: E402


class BackBar(unittest.TestCase):
    def has_bar(self, page):
        page = page if isinstance(page, str) else page.decode()
        self.assertIn("class='pn-b'", page)
        self.assertIn(".pn-b", page)                       # its style came along
        self.assertNotIn("__NAV", page)                    # no placeholder left behind

    def test_connect_espn(self):
        self.has_bar(E.CONNECT_PAGE)
        self.assertIn('var H="/",O=false', E.CONNECT_PAGE)  # opened fresh (Safari after the bookmark): lands on the app

    def test_sign_in_only_when_the_app_opened_it(self):
        self.has_bar(A.LOGIN_PAGE)
        self.assertIn("O=true", A.LOGIN_PAGE)              # the first screen of a signed-out app has nothing to go back to

    def test_server_pages(self):
        import server as S
        self.has_bar(S.plain_page("Yahoo is coming soon", "<p>x</p>"))
        self.has_bar(S.yahoo_pick_page([]))
        self.has_bar(S.invite_page())

    def test_swipe_and_back_logic(self):
        b = pagenav.bar("/")
        self.assertIn("history.back()", b)                 # came from the app: back to where you were
        self.assertIn("touchstart", b)                     # edge swipe
        self.assertIn("pageshow", b)                       # a restored page isn't left slid away

    def test_iphone_swipe_back_is_never_doubled(self):
        # iPhone draws its own swipe back when there is a page to go back to; ours on top of it left black gaps
        # (user, 2026-12-16, Ryft Control > Settings), so ours stands down there
        b = pagenav.bar("/")
        self.assertIn("SYS=IOS&&!NAT&&history.length>1", b)
        self.assertIn("if(SYS||e.touches.length!==1", b)
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function cfgGo(k)", js)              # Settings pages push over Settings (page underneath shows)
        self.assertIn("function nuBuild(to)", js)           # main screens: the screen you return to is under the swipe
        self.assertIn("sessionStorage.setItem('fh_ret_y'", js)  # the sheet comes back exactly as iPhone's picture showed it

    def test_app_sheets_swipe_back(self):
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function cfgReturn()", js)
        self.assertIn("bootSafe(cfgReturn,'cfgReturn')", js)
        self.assertIn("querySelector('.gm-back')", js)


class SetupLook(unittest.TestCase):
    """Setup pages share one current-iOS onboarding look (user, 2026-12-10: Connect ESPN "looks antiquated")."""
    def test_pages_use_the_shared_look(self):
        import server as S
        for page in (E.CONNECT_PAGE, A.LOGIN_PAGE, S.plain_page("Yahoo is coming soon", "x").decode(),
                     S.yahoo_pick_page([]).decode(), S.onboard_page({}).decode()):
            self.assertIn("main.ob{", page)
            self.assertIn("class=\"ob", page.replace("class=ob", "class=\"ob"))
            self.assertNotIn("__OB", page)

    def test_connect_steps_go_back_one_at_a_time(self):
        self.assertIn("window.pnBack=", E.CONNECT_PAGE)
        self.assertIn("window.pnBack&&window.pnBack()", pagenav.bar("/"))


if __name__ == "__main__":
    unittest.main()
