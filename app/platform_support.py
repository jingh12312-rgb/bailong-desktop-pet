"""Platform paths and optional macOS desktop integration."""
import os
import sys
from pathlib import Path

def resource_root():
    if not getattr(sys,'frozen',False):return Path(__file__).resolve().parents[1]
    executable=Path(sys.executable).resolve()
    return executable.parents[1]/'Resources' if sys.platform=='darwin' else executable.parent

def user_data():
    if os.environ.get('BAILONG_DATA_DIR'):return Path(os.environ['BAILONG_DATA_DIR'])
    if sys.platform=='darwin':return Path.home()/'Library/Application Support/BailongPet'
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local/share')/'BailongPet'

def state_root():
    return user_data() if sys.platform=='darwin' else resource_root()

def configure_mac_window(widget):
    if sys.platform!='darwin':return
    try:
        import objc
        from AppKit import NSWindowCollectionBehaviorCanJoinAllSpaces,NSWindowCollectionBehaviorFullScreenAuxiliary
        view=objc.objc_object(c_void_p=int(widget.winId()))
        window=view.window()
        window.setCollectionBehavior_(window.collectionBehavior()|NSWindowCollectionBehaviorCanJoinAllSpaces|NSWindowCollectionBehaviorFullScreenAuxiliary)
    except (ImportError,AttributeError,ValueError):pass

def mac_fullscreen():
    try:
        import Quartz as q
        from AppKit import NSWorkspace
        front=NSWorkspace.sharedWorkspace().frontmostApplication()
        pid=front.processIdentifier()
        if pid==os.getpid():return False
        from desktop_visibility import app_fullscreen
        displays=q.CGGetActiveDisplayList(32,None,None)[1]
        monitors=[]
        for display in displays:
            r=q.CGDisplayBounds(display);monitors.append((r.origin.x,r.origin.y,r.origin.x+r.size.width,r.origin.y+r.size.height))
        windows,strips=[],[]
        for w in q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly|q.kCGWindowListExcludeDesktopElements,q.kCGNullWindowID) or []:
            if w.get(q.kCGWindowOwnerPID)!=pid:continue
            b=w[q.kCGWindowBounds];r=(b['X'],b['Y'],b['X']+b['Width'],b['Y']+b['Height'])
            # Any of the app's windows may be the notch strip (layer 26, alpha 0 when tested).
            strips.append(r)
            # Native fullscreen adds a transparent title-bar strip above the screen,
            # often listed first; skip invisible windows and check every remaining one.
            if w.get(q.kCGWindowLayer)==0 and w.get(q.kCGWindowAlpha,1)>0:windows.append(r)
        return app_fullscreen(windows,strips,monitors)
    except (ImportError,AttributeError,KeyError,TypeError):pass
    return False
