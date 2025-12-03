import ctypes
from ctypes import windll, byref, Structure, c_void_p, c_int, c_float, POINTER, c_uint, c_ushort, c_long, c_wchar, c_wchar_p

# Constants
SM_CMONITORS = 80

class RECT(Structure):
    _fields_ = [("left", c_long), ("top", c_long), ("right", c_long), ("bottom", c_long)]

class MONITORINFOEX(Structure):
    _fields_ = [
        ("cbSize", c_uint),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", c_uint),
        ("szDevice", c_wchar * 32)
    ]

class MAGTRANSFORM(Structure):
    _fields_ = [("v", c_float * 9)] # 3x3 matrix

# Load DLLs
user32 = windll.user32
gdi32 = windll.gdi32
magnification = ctypes.CDLL('Magnification.dll')

# Initialize Magnification API
magnification.MagInitialize()

def set_grayscale(enable: bool):
    """
    Enables or disables system-wide grayscale using the Magnification API.
    """
    matrix = MAGTRANSFORM()
    if enable:
        pass
    else:
        pass

class MAGCOLOREFFECT(Structure):
    _fields_ = [("transform", c_float * 25)] # 5x5 matrix

def set_fullscreen_color_effect(matrix_list):
    """
    Applies a 5x5 color matrix to the full screen.
    matrix_list: List of 25 floats.
    """
    effect = MAGCOLOREFFECT()
    for i in range(25):
        effect.transform[i] = matrix_list[i]
    
    # Ret value is BOOL
    return magnification.MagSetFullscreenColorEffect(byref(effect))

def set_grayscale_active(active: bool):
    if active:
        # Grayscale matrix
        r, g, b = 0.2126, 0.7152, 0.0722
        mat = [
            r, r, r, 0, 0,
            g, g, g, 0, 0,
            b, b, b, 0, 0,
            0, 0, 0, 1, 0,
            0, 0, 0, 0, 1
        ]
        set_fullscreen_color_effect(mat)
    else:
        # Identity
        mat = [
            1, 0, 0, 0, 0,
            0, 1, 0, 0, 0,
            0, 0, 1, 0, 0,
            0, 0, 0, 1, 0,
            0, 0, 0, 0, 1
        ]
        set_fullscreen_color_effect(mat)


# Gamma Control
class RAMP(Structure):
    _fields_ = [("Red", c_ushort * 256),
                ("Green", c_ushort * 256),
                ("Blue", c_ushort * 256)]

def get_monitors():
    """
    Returns a list of monitors:
    [{"name": "\\\\.\\DISPLAY1", "handle": hMonitor, "rect": (left, top, right, bottom)}, ...]
    """
    monitors = []
    
    def monitor_enum_proc(hMonitor, hdcMonitor, lprcMonitor, dwData):
        mi = MONITORINFOEX()
        mi.cbSize = ctypes.sizeof(MONITORINFOEX)
        if user32.GetMonitorInfoW(hMonitor, byref(mi)):
            r = mi.rcMonitor
            monitors.append({
                "name": mi.szDevice,
                "handle": hMonitor,
                "rect": (r.left, r.top, r.right, r.bottom)
            })
        return True

    MONITORENUMPROC = ctypes.WINFUNCTYPE(c_int, c_int, c_int, POINTER(RECT), c_int)
    callback = MONITORENUMPROC(monitor_enum_proc)
    user32.EnumDisplayMonitors(None, None, callback, 0)
    
    return monitors

def set_gamma(brightness=128, contrast=128, r_bal=128, g_bal=128, b_bal=128, target_monitor=None):
    """
    Sets the gamma ramp.
    target_monitor: Device name string (e.g. "\\\\.\\DISPLAY1"). If None, applies to ALL.
    """
    ramp = RAMP()
    
    b_off = (brightness - 128) * 256 
    c_factor = (contrast + 1) / 129.0 
    
    rf = r_bal / 128.0
    gf = g_bal / 128.0
    bf = b_bal / 128.0
    
    for i in range(256):
        val = (i * 256 - 32768) * c_factor + 32768
        val += b_off
        def clamp(x): return max(0, min(65535, int(x)))
        ramp.Red[i] = clamp(val * rf)
        ramp.Green[i] = clamp(val * gf)
        ramp.Blue[i] = clamp(val * bf)
        
    if target_monitor:
        # Optimization: Create DC directly for target device
        dc = gdi32.CreateDCW(None, target_monitor, None, None)
        if dc:
            gdi32.SetDeviceGammaRamp(dc, byref(ramp))
            gdi32.DeleteDC(dc)
    else:
        # Apply to all monitors
        def monitor_enum_proc(hMonitor, hdcMonitor, lprcMonitor, dwData):
            mi = MONITORINFOEX()
            mi.cbSize = ctypes.sizeof(MONITORINFOEX)
            if user32.GetMonitorInfoW(hMonitor, byref(mi)):
                dc = gdi32.CreateDCW(None, mi.szDevice, None, None)
                if dc:
                    gdi32.SetDeviceGammaRamp(dc, byref(ramp))
                    gdi32.DeleteDC(dc)
            return True

        MONITORENUMPROC = ctypes.WINFUNCTYPE(c_int, c_int, c_int, POINTER(RECT), c_int)
        callback = MONITORENUMPROC(monitor_enum_proc)
        user32.EnumDisplayMonitors(None, None, callback, 0)

def reset_gamma(target_monitor=None):
    set_gamma(128, 128, 128, 128, 128, target_monitor)
