import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from desktop_visibility import covers_monitor, app_fullscreen
from pet import Pet

app=QApplication.instance() or QApplication([])

# Real window lists recorded on an M1 Pro (macOS 14.8.9): an external 1920x1080
# main screen plus the notched built-in screen to its right.
EXTERNAL=(0,0,1920,1080); NOTCH=(1920,98,3432,1080); MONITORS=[EXTERNAL,NOTCH]

class MacFullscreenGeometryTests(unittest.TestCase):
    def check(self, all_rects, visible, expected):
        self.assertEqual(app_fullscreen(visible, all_rects, MONITORS), expected)

    def test_external_fullscreen(self):
        strip=(0,-44,1920,0); main=(0,0,1920,1080)
        self.check([strip,main],[main],True)

    def test_notch_fullscreen_electron_app(self):
        notch=(1920,98,3432,135); title=(1920,135,3432,179); main=(1920,135,3432,1080)
        self.check([notch,title,main],[main],True)

    def test_notch_fullscreen_native_app(self):
        notch=(1920,98,3432,135); toolbar=(1920,135,3432,203); main=(1920,135,3432,1080)
        self.check([notch,toolbar,main],[toolbar,main],True)

    def test_zoomed_window_on_notch_screen_is_not_fullscreen(self):
        status=(1207,0,1247,24); main=(1920,136,3432,1080)
        self.check([status,main],[main],False)

    def test_ordinary_window(self):
        status=(1205,0,1245,24); main=(228,54,1740,941)
        self.check([status,main],[main],False)

class VisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pet=Pet()

    @classmethod
    def tearDownClass(cls):
        cls.pet.close()

    def setUp(self):
        self.pet.manual_hidden=False;self.pet.fullscreen_hidden=False
        self.pet.apply_visibility()

    def test_monitor_bounds(self):
        self.assertTrue(covers_monitor((0,0,1920,1080),(0,0,1920,1080)))
        self.assertFalse(covers_monitor((0,0,1920,1040),(0,0,1920,1080)))
        self.assertTrue(covers_monitor((-1920,0,0,1080),(-1920,0,0,1080)))
        self.assertFalse(covers_monitor((0,0,1920,1080),(-1920,0,0,1080)))

    def test_manual_hide_survives_fullscreen_exit(self):
        p=self.pet
        with patch.object(p.tray,'isVisible',return_value=True):p.set_manual_hidden(True)
        p.fullscreen_hidden=True;p.apply_visibility()
        p.fullscreen_hidden=False;p.apply_visibility()
        self.assertFalse(p.isVisible());self.assertFalse(p.tick.isActive())
        p.set_manual_hidden(False)
        self.assertTrue(p.isVisible());self.assertTrue(p.tick.isActive())

    def test_auto_restore_and_suppressed_bubbles(self):
        p=self.pet;p.fullscreen_hidden=True;p.apply_visibility()
        p.say('hidden');self.assertFalse(p.bubble.isVisible())
        p.set_manual_hidden(False);self.assertFalse(p.isVisible())
        p.fullscreen_hidden=False;p.apply_visibility();self.assertTrue(p.isVisible())

    def test_identical_menus(self):
        p=self.pet;p.refresh_tray_menu()
        menu=p.context_menu()
        self.assertEqual([a.text() for a in menu.actions()],[a.text() for a in p.tray_menu.actions()])
        self.assertEqual(menu.actions()[0].text(),'隐藏桌宠')
        menu.deleteLater()

if __name__=='__main__':unittest.main()
