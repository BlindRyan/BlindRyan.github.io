"""VoiceOver support: spoken announcements and names for controls."""

import ctypes

import AppKit
import objc
import wx


class Speaker:
    """Sends announcements to VoiceOver through the normal macOS accessibility
    system, so no VoiceOver settings need changing."""

    def output(self, text, interrupt=False):
        # A short wait lets VoiceOver finish reacting to a focus change first.
        wx.CallLater(250, self._post, text, interrupt)

    def _post(self, text, interrupt):
        app = AppKit.NSApplication.sharedApplication()
        AppKit.NSAccessibilityPostNotificationWithUserInfo(
            app.mainWindow() or app,
            AppKit.NSAccessibilityAnnouncementRequestedNotification,
            {AppKit.NSAccessibilityAnnouncementKey: text,
             AppKit.NSAccessibilityPriorityKey: 90 if interrupt else 50})


def native(control):
    view = objc.objc_object(c_void_p=ctypes.c_void_p(int(control.GetHandle())))
    # Lists and multi-line boxes sit inside a scroll view.
    if view.isKindOfClass_(AppKit.NSScrollView):
        view = view.documentView()
    return view


def label(control, text):
    native(control).setAccessibilityLabel_(text)
