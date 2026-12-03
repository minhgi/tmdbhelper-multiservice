""" The dialog of the WeTrakr authorization: a QR code of the activation page (with the code in the link), the address, the code to enter and the time left.
Built from plain Kodi window controls (no skin file), so it looks the same in every skin. If anything about it fails (no folder to draw the
picture in, a window that cannot be created) the old text dialog is used instead, so signing in never depends on the QR code. """
import os
import threading
import time
import xbmcgui
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import ADDONDATA

ACTION_CLOSEWINDOW = (9, 10, 92, 216, 247, 257, 275, 61467, 61448)  # back, previous menu, close, ... (the same list the other windows use)
QR_SCALE = 16  # pixels per module in the picture; it is shown smaller (smooth), which scans better than a picture drawn at its shown size
TEXT = '0xFFFFFFFF'
MUTED = '0xFFB8B8B8'
ACCENT = '[COLOR FF4FC3F7]'


class _AuthWindow(xbmcgui.WindowDialog):
    """ A window that remembers that the user pressed Back (and goes away at once, not at the next poll) """

    def __init__(self):
        self.canceled = False

    def onAction(self, action):
        if action.getId() in ACTION_CLOSEWINDOW:
            self.canceled = True
            try:
                self.close()
            except Exception:
                pass


def _clock(seconds):
    seconds = max(int(seconds), 0)
    return f'{seconds // 60}:{seconds % 60:02d}'


class WeTrakrAuthDialog:
    """ create() / update(percent, seconds_left) / iscanceled() / close(), the calls DialogProgress had in the sign-in loop """

    def __init__(self, url, user_code, service='WeTrakr', qr_link=None):
        # service: the name shown in the title and the log (the same dialog serves Trakt, MDBList and Simkl); qr_link: the complete link the QR opens,
        # when the provider has one with the code in it. Without it the link is built the WeTrakr way (address?code=<code>&platform=kodi).
        self._url = url
        self._code = user_code
        self._service = service
        self._qr_link = qr_link
        self._window = None
        self._status = None
        self._files = []
        self._fallback = None
        self._deadline = None  # the window counts down by the clock: the caller only updates once per poll of the service
        self._shown = None
        self._ticker = None
        self._stop = threading.Event()

    @property
    def uses_window(self):
        return self._window is not None

    def create(self):
        try:
            self._create_window()
        except Exception as exc:  # the QR dialog is a nicety: any failure means the text dialog
            kodi_log(f'{self._service}: QR dialog not available ({type(exc).__name__}: {exc}), using the text dialog', 1)
            self._close_window()
            self._fallback = xbmcgui.DialogProgress()
            self._fallback.create(self._service, f'Visit [B]{self._url}[/B]\nCode: [B]{self._code}[/B]')

    def _picture(self, name, data):
        import xbmcvfs
        # not special://temp: with the YouTube add-on disabled Kodi does not draw pictures from there (GitHub issue #15)
        folder = xbmcvfs.translatePath(ADDONDATA)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, 'wb') as f:
            f.write(data)
        self._files.append(path)
        return path

    @property
    def qr_target(self):
        """ What the QR code opens: the activation page with the code already filled in (the link WeTrakr's own Kodi add-on shows), so scanning it needs
        no typing. The code stays on screen for anyone who types the address instead. """
        if self._qr_link:
            return self._qr_link
        from urllib.parse import quote
        return f'{self._url}{"&" if "?" in self._url else "?"}code={quote(self._code, safe="")}&platform=kodi'

    def _qr_matrix(self):
        from tmdbhelper.lib.api.wetrakr import qrcode
        try:
            target = self.qr_target
            return target, qrcode.make_matrix(target)
        except ValueError:  # too long for the encoder: the plain address, the code is then typed
            return self._url, qrcode.make_matrix(self._url)

    def _create_window(self):
        from zlib import crc32
        from tmdbhelper.lib.api.wetrakr import qrcode
        target, matrix = self._qr_matrix()
        qr = self._picture(f'tmdbhelper_{self._service.lower()}_qr_{crc32(target.encode()) & 0xFFFFFFFF:08x}.png', qrcode.png_bytes(matrix, scale=QR_SCALE))
        panel = self._picture('tmdbhelper_wetrakr_panel.png', qrcode.solid_png((18, 18, 18, 235)))
        window = _AuthWindow()
        add = window.addControl
        add(xbmcgui.ControlImage(190, 110, 900, 500, panel))
        add(xbmcgui.ControlLabel(230, 135, 820, 40, f'[B]Authorize TMDb Helper with {self._service}[/B]', font='font13', textColor=TEXT))
        add(xbmcgui.ControlImage(230, 200, 320, 320, qr))
        if not self._code:  # a sign-in with no code to type (TMDb user): the link is only in the QR code
            add(xbmcgui.ControlLabel(590, 200, 470, 30, 'Scan the QR code with your phone,', font='font13', textColor=TEXT))
            add(xbmcgui.ControlLabel(590, 230, 470, 30, 'then approve the request on the page.', font='font13', textColor=TEXT))
            add(xbmcgui.ControlLabel(590, 300, 470, 30, 'The link is also written to the Kodi log.', font='font13', textColor=MUTED))
            self._add_status(window, add)
            return
        add(xbmcgui.ControlLabel(590, 200, 470, 30, 'Scan the QR code with your phone:', font='font13', textColor=TEXT))
        add(xbmcgui.ControlLabel(590, 230, 470, 30, 'the page opens with the code filled in.', font='font13', textColor=MUTED))
        add(xbmcgui.ControlLabel(590, 280, 470, 30, 'Or open this page on any device:', font='font13', textColor=TEXT))
        add(xbmcgui.ControlLabel(590, 310, 470, 30, f'[B]{self._url}[/B]', font='font13', textColor=TEXT))
        add(xbmcgui.ControlLabel(590, 350, 470, 30, 'and enter this code:', font='font13', textColor=TEXT))
        add(xbmcgui.ControlLabel(590, 380, 470, 50, f'[B]{ACCENT}{self._code}[/COLOR][/B]', font='font30', textColor=TEXT))
        self._add_status(window, add)

    def _add_status(self, window, add):
        import xbmcgui
        self._status = xbmcgui.ControlLabel(590, 440, 470, 30, 'Waiting for approval...', font='font13', textColor=MUTED)
        add(self._status)
        add(xbmcgui.ControlLabel(590, 480, 470, 30, 'Press Back to cancel', font='font13', textColor=MUTED))
        window.show()
        self._window = window

    def update(self, percent, seconds_left):
        if self._window is not None:
            # the caller counts whole poll intervals, which falls behind the clock: only ever move the end earlier
            deadline = time.monotonic() + max(seconds_left, 0)
            self._deadline = deadline if self._deadline is None else min(self._deadline, deadline)
            self._tick()
            if self._ticker is None:
                self._stop.clear()
                self._ticker = threading.Thread(target=self._run_ticker, daemon=True)
                self._ticker.start()
        elif self._fallback is not None:
            self._fallback.update(percent)

    def _tick(self):
        text = f'Waiting for approval... {_clock(self._deadline - time.monotonic() + 0.99)} left'
        if text == self._shown:
            return
        try:
            self._status.setLabel(text)
            self._shown = text
        except Exception:
            pass

    def _run_ticker(self):
        from xbmc import Monitor
        monitor = Monitor()  # a caller that returns on shutdown never closes the dialog: stop with Kodi too
        while not self._stop.is_set() and not monitor.waitForAbort(0.2):
            self._tick()

    def iscanceled(self):
        if self._window is not None:
            return bool(self._window.canceled)
        return bool(self._fallback and self._fallback.iscanceled())

    def _close_window(self):
        ticker, self._ticker = self._ticker, None
        if ticker is not None:
            self._stop.set()
            ticker.join(1)
        window, self._window = self._window, None
        if window is not None:
            try:
                window.close()
            except Exception:
                pass
        for path in self._files:
            try:
                os.remove(path)
            except OSError:
                pass
        self._files = []

    def close(self):
        self._close_window()
        fallback, self._fallback = self._fallback, None
        if fallback is not None:
            fallback.close()
