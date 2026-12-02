"""Windows selection, hotkeys and optional per-user startup registration."""
import ctypes
from ctypes import wintypes
import sys
import time
import logging
import winreg
from core import ROOT

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
ole32 = ctypes.WinDLL("ole32", use_last_error=True)
ole32.OleDuplicateData.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.UINT]
ole32.OleDuplicateData.restype = wintypes.HANDLE


class STGMEDIUM(ctypes.Structure):
    _fields_ = [("tymed", wintypes.DWORD), ("handle", wintypes.HANDLE), ("release", ctypes.c_void_p)]


ole32.ReleaseStgMedium.argtypes = [ctypes.POINTER(STGMEDIUM)]


class ClipboardSnapshot:
    """Own duplicated native handles, including exact rich-text/image payloads."""
    def __init__(self):
        self.formats = []
        for attempt in range(6):
            try:
                self._capture()
                return
            except Exception as exc:
                self.close()
                if attempt == 5:
                    logging.warning("Clipboard snapshot failed: %s", exc, exc_info=True)
                    raise ValueError("Не удалось безопасно сохранить буфер обмена. Повторите горячую клавишу или вставьте текст вручную; исходные данные не изменены.") from exc
                time.sleep(.04)

    def _capture(self):
        import win32clipboard
        self.formats = []
        try:
            win32clipboard.OpenClipboard()
            try:
                number = 0
                seen_formats = False
                while number := win32clipboard.EnumClipboardFormats(number):
                    seen_formats = True
                    if number == 128:  # CF_OWNERDISPLAY contains display bookkeeping, not a data handle.
                        continue
                    if number >= 0xC000 and win32clipboard.GetClipboardFormatName(number) in ("DataObject", "Ole Private Data"):
                        continue  # These contain OLE bookkeeping pointers, not user payload.
                    try:
                        handle = win32clipboard.GetClipboardDataHandle(number)
                        duplicate = ole32.OleDuplicateData(handle, number, 0)
                        if not duplicate:
                            raise OSError("OleDuplicateData failed")
                    except Exception as exc:
                        raise OSError(f"Clipboard format {number} could not be preserved") from exc
                    self.formats.append([number, duplicate])
                if seen_formats and not self.formats:
                    raise ValueError("В буфере есть только непередаваемые данные владельца.")
                self.sequence = user32.GetClipboardSequenceNumber()
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            self.close()
            raise

    def restore(self, expected_sequence):
        import win32clipboard
        for attempt in range(20):
            try:
                win32clipboard.OpenClipboard()
                break
            except Exception:
                if attempt == 19:
                    raise
                time.sleep(.02)
        try:
            # Check while the clipboard is locked, so newer user data cannot race restoration.
            if user32.GetClipboardSequenceNumber() != expected_sequence:
                return
            win32clipboard.EmptyClipboard()
            for entry in self.formats:
                number, handle = entry
                if not user32.SetClipboardData(number, handle):
                    raise OSError("Не удалось восстановить буфер обмена.")
                entry[1] = None  # Windows now owns this duplicated handle.
        finally:
            win32clipboard.CloseClipboard()

    def close(self):
        for number, handle in self.formats:
            if handle:
                medium = STGMEDIUM({2: 16, 9: 16, 130: 16, 3: 32, 131: 32, 14: 64, 142: 64}.get(number, 1), handle, None)
                ole32.ReleaseStgMedium(ctypes.byref(medium))
        self.formats.clear()


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("value",)
    _fields_ = [("type", wintypes.DWORD), ("value", INPUTUNION)]


def send_keys(keys):
    items = (INPUT * len(keys))(*(INPUT(type=1, value=INPUTUNION(ki=KEYBDINPUT(wVk=key, dwFlags=flags)))
                                  for key, flags in keys))
    if user32.SendInput(len(items), items, ctypes.sizeof(INPUT)) != len(items):
        raise OSError("Windows не разрешила копирование. Возможно, исходная программа запущена от администратора.")


def capture_selection(expected_window):
    started = time.perf_counter()
    import pythoncom
    import win32clipboard
    import comtypes
    pythoncom.CoInitialize()
    try:
        # Wait for the triggering modifier keys to be physically released.
        deadline = time.monotonic() + 2
        while any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x10, 0x11, 0x12, 0x20, 0x5B, 0x5C)):
            if time.monotonic() > deadline:
                raise ValueError("Отпустите клавиши и повторите команду.")
            time.sleep(.02)
        if user32.GetForegroundWindow() != expected_window:
            raise ValueError("Окно изменилось во время захвата. Выделите текст и повторите команду.")
        try:
            from comtypes.client import CreateObject, GetModule
            api = GetModule("UIAutomationCore.dll")
            automation = CreateObject(api.CUIAutomation8, interface=api.IUIAutomation2)
            automation.ConnectionTimeout = 500
            automation.TransactionTimeout = 500
            element = automation.GetFocusedElement()
            if element.CurrentIsPassword:
                raise PermissionError("Озвучка поля пароля отключена.")
            process_id = element.CurrentProcessId
            for _ in range(8):
                if not element or element.CurrentProcessId != process_id:
                    break
                if element.CurrentIsPassword:
                    raise PermissionError("Озвучка поля пароля отключена.")
                try:
                    pattern = element.GetCurrentPattern(10014).QueryInterface(api.IUIAutomationTextPattern)
                    selections = pattern.GetSelection()
                    text = "\n".join(selections.GetElement(i).GetText(100000) for i in range(selections.Length)).strip()
                    if text:
                        if user32.GetForegroundWindow() != expected_window:
                            raise ValueError("Окно изменилось во время захвата.")
                        logging.info("Selection capture: UIA %.3fs", time.perf_counter() - started)
                        return text
                except PermissionError:
                    raise
                except Exception:
                    pass
                element = automation.ControlViewWalker.GetParentElement(element)
        except PermissionError:
            raise
        except Exception:
            pass  # Non-UIA controls still commonly support Ctrl+C.
        if user32.GetForegroundWindow() != expected_window:
            raise ValueError("Окно изменилось во время захвата. Повторите команду.")
        original = ClipboardSnapshot()
        try:
            before = original.sequence
            if user32.GetForegroundWindow() != expected_window:
                raise ValueError("Окно изменилось во время захвата. Повторите команду.")
            if user32.GetClipboardSequenceNumber() != before:
                raise ValueError("Буфер обмена изменился во время захвата. Повторите команду.")
            send_keys([(0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2)])
            deadline = time.monotonic() + 1.5
            while user32.GetClipboardSequenceNumber() == before:
                if time.monotonic() > deadline:
                    raise ValueError("Не удалось получить выделение. Проверьте, что текст выделен и поддерживает копирование.")
                time.sleep(.02)
            copied_sequence = user32.GetClipboardSequenceNumber()
            text = ""
            try:
                for attempt in range(20):
                    try:
                        win32clipboard.OpenClipboard()
                        try:
                            if user32.GetClipboardSequenceNumber() != copied_sequence:
                                raise ValueError("Появилось новое копирование. Повторите команду озвучки.")
                            if win32clipboard.IsClipboardFormatAvailable(13):
                                text = win32clipboard.GetClipboardData(13)
                            copied_sequence = user32.GetClipboardSequenceNumber()
                        finally:
                            win32clipboard.CloseClipboard()
                        break
                    except Exception:
                        if attempt == 19:
                            raise
                        time.sleep(.02)
            finally:
                original.restore(copied_sequence)
            if not text.strip():
                raise ValueError("В выделении нет копируемого текста.")
            logging.info("Selection capture: clipboard %.3fs", time.perf_counter() - started)
            return text.strip()
        finally:
            original.close()
    finally:
        pythoncom.CoUninitialize()


def set_autostart(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
        if enabled:
            command = f'"{ROOT / "runtime" / "pythonw.exe"}" "{ROOT / "app.py"}" --autostart'
            winreg.SetValueEx(key, "LocalTextNarration", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "LocalTextNarration")
            except FileNotFoundError:
                pass


def hotkey_parts(text):
    pieces = text.upper().replace(" ", "").split("+")
    modifiers = 0x4000  # MOD_NOREPEAT
    for item in pieces[:-1]:
        if item not in {"CTRL", "ALT", "SHIFT", "WIN"}:
            raise ValueError("Используйте Ctrl, Alt, Shift или Win и одну клавишу.")
        modifiers |= {"CTRL": 2, "ALT": 1, "SHIFT": 4, "WIN": 8}[item]
    last = pieces[-1]
    if last == "SPACE":
        key = 0x20
    elif len(last) == 1 and last.isascii() and last.isalnum():
        key = ord(last)
    elif last.startswith("F") and last[1:].isdigit() and 1 <= int(last[1:]) <= 24:
        key = 0x70 + int(last[1:]) - 1
    else:
        raise ValueError("Последняя клавиша: Space, буква, цифра или F1–F24.")
    if modifiers == 0x4000:
        raise ValueError("Нужно хотя бы одно сочетание с Ctrl, Alt, Shift или Win.")
    return modifiers, key
