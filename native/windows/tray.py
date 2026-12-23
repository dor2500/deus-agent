"""The DEUS icon next to the Windows clock, where a minimized DEUS keeps listening."""

import ctypes
from ctypes import wintypes
from typing import Callable

_TOPMOST, _NOT_TOPMOST = -1, -2
_KEEP_PLACE = 0x0001 | 0x0002 | 0x0010  # Same size, same position, no activation.


def _stay_fast() -> None:
    """Windows slows down programs without a visible window, and hearing the wake phrase would lag."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    speed = (wintypes.ULONG * 3)(1, 1, 0)  # Version 1: control the execution speed, and do not limit it.
    kernel.SetProcessInformation(wintypes.HANDLE(kernel.GetCurrentProcess()), 4, speed, ctypes.sizeof(speed))


class Tray:
    """Must be created on a thread other than the window's, after the window is shown."""

    def __init__(self, window, icon: str, show: Callable[[], None], leave: Callable[[], None],
                 minimize: Callable[[], None], on_visible: Callable[[bool], None]):
        import clr

        clr.AddReference("System.Drawing")
        clr.AddReference("System.Windows.Forms")
        self._form = window.native
        self._explained = False
        _stay_fast()
        self._on_window_thread(lambda: self._create(icon, show, leave, minimize, on_visible))

    def _handle(self) -> wintypes.HWND:
        return wintypes.HWND(self._form.Handle.ToInt64())

    def _on_window_thread(self, work: Callable[[], None]) -> None:
        from System import Action

        # Waiting here could freeze both threads, so this only queues the work.
        self._form.BeginInvoke(Action(work))

    def _create(self, icon: str, show: Callable[[], None], leave: Callable[[], None],
                minimize: Callable[[], None], on_visible: Callable[[bool], None]) -> None:
        import System.Windows.Forms as Forms
        from System.Drawing import Icon

        menu = Forms.ContextMenuStrip()
        menu.RightToLeft = Forms.RightToLeft.Yes
        menu.Items.Add("פתיחת דאוס").Click += lambda *_: show()
        menu.Items.Add("יציאה").Click += lambda *_: leave()
        self._icon = Forms.NotifyIcon()
        self._icon.Icon = Icon(icon, Forms.SystemInformation.SmallIconSize)
        self._icon.Text = "דאוס"
        self._icon.ContextMenuStrip = menu
        self._icon.MouseClick += lambda _, event: show() if event.Button == Forms.MouseButtons.Left else None
        self._icon.BalloonTipClicked += lambda *_: show()
        self._icon.Visible = True

        def resized(*_):
            if not ctypes.windll.user32.IsWindowVisible(self._handle()):
                return
            # A second copy of DEUS brings the window back from outside, and the form may miss that.
            if not self._form.Visible:
                self._form.Show()
            # The taskbar and keyboard shortcuts minimize too.
            if self._form.WindowState == Forms.FormWindowState.Minimized:
                minimize()

        self._form.Resize += resized
        self._form.VisibleChanged += lambda *_: on_visible(bool(self._form.Visible))
        # Windows would otherwise leave a dead icon behind.
        self._form.FormClosed += lambda *_: self._icon.Dispose()

    def hide(self, explanation: str) -> None:
        """Take the window off the screen and the taskbar. Explains itself once."""
        def work():
            self._form.Hide()
            if not self._explained:
                self._explained = True
                self._icon.ShowBalloonTip(5000, "דאוס כאן, ליד השעון", explanation, 0)

        self._on_window_thread(work)

    def show(self, on_top: bool) -> None:
        def work():
            import System.Windows.Forms as Forms

            self._form.Show()
            self._form.WindowState = Forms.FormWindowState.Normal
            self._form.Activate()
            # Windows may refuse focus to a program in the background. This still puts DEUS in view.
            for place in (_TOPMOST,) if on_top else (_TOPMOST, _NOT_TOPMOST):
                ctypes.windll.user32.SetWindowPos(self._handle(), wintypes.HWND(place), 0, 0, 0, 0, _KEEP_PLACE)

        self._on_window_thread(work)
