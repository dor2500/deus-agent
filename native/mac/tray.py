"""The DEUS icon in the macOS menu bar, where a minimized DEUS keeps listening."""

from typing import Callable

import AppKit
import Foundation
import objc
from PyObjCTools import AppHelper

_ICON_SIZE = 18
# Keeps macOS from slowing the microphone down while no window is visible.
_STAY_AWAKE = 0x00FFFFFF & ~(1 << 20)


class _Target(AppKit.NSObject):
    def initWithActions_(self, actions):
        self = objc.super(_Target, self).init()
        self.actions = actions
        return self

    def open_(self, _sender):
        self.actions[0]()

    def leave_(self, _sender):
        self.actions[1]()


class Tray:
    def __init__(self, window, icon: str, show: Callable[[], None], leave: Callable[[], None],
                 minimize: Callable[[], None], on_visible: Callable[[bool], None]):
        self._window = window
        self._activity = Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            _STAY_AWAKE, "Listening for the wake phrase")
        window.events.minimized += minimize
        # A click on the Dock icon brings the app back without asking DEUS.
        center = Foundation.NSNotificationCenter.defaultCenter()
        self._watching = [
            center.addObserverForName_object_queue_usingBlock_(name, None, None, lambda _, seen=seen: on_visible(seen))
            for name, seen in ((AppKit.NSApplicationDidHideNotification, False),
                               (AppKit.NSApplicationDidUnhideNotification, True))]
        AppHelper.callAfter(self._create, icon, show, leave)

    def _create(self, icon: str, show: Callable[[], None], leave: Callable[[], None]) -> None:
        self._target = _Target.alloc().initWithActions_((show, leave))
        self._item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        image = AppKit.NSImage.alloc().initWithContentsOfFile_(icon)
        image.setSize_((_ICON_SIZE, _ICON_SIZE))
        self._item.button().setImage_(image)
        self._item.button().setToolTip_("דאוס")
        menu = AppKit.NSMenu.alloc().init()
        for title, action in (("פתיחת דאוס", "open:"), ("יציאה", "leave:")):
            menu.addItemWithTitle_action_keyEquivalent_(title, action, "").setTarget_(self._target)
        self._item.setMenu_(menu)

    def hide(self, _explanation: str) -> None:
        # A hidden app comes back by itself when its Dock icon is clicked.
        AppHelper.callAfter(AppKit.NSApplication.sharedApplication().hide_, None)

    def show(self, _on_top: bool) -> None:
        def work():
            app = AppKit.NSApplication.sharedApplication()
            app.unhide_(None)
            window = self._window.native
            if window.isMiniaturized():
                window.deminiaturize_(None)
            app.activateIgnoringOtherApps_(True)
            window.makeKeyAndOrderFront_(None)

        AppHelper.callAfter(work)
