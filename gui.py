import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
import utils
import ctypes
from ctypes import windll
import keyboard

class OverlayWindow:
    def __init__(self, root, rect=None):
        self.top = tk.Toplevel(root)
        self.top.title("Dimmer Overlay")
        self.top.attributes("-alpha", 0.0) # Start invisible
        self.top.attributes("-topmost", True)
        self.top.overrideredirect(True)
        self.top.configure(bg='black')
        
        if rect:
            # Geometry format: WxH+X+Y
            w = rect[2] - rect[0]
            h = rect[3] - rect[1]
            x = rect[0]
            y = rect[1]
            self.top.geometry(f"{w}x{h}+{x}+{y}")
        else:
            self.top.attributes("-fullscreen", True)
        
        # Wait for window to be ready before messing with style
        self.top.update_idletasks()
        self.top.after(100, self.make_click_through)
        
    def make_click_through(self):
        try:
            hwnd = windll.user32.GetParent(self.top.winfo_id())
            style = windll.user32.GetWindowLongW(hwnd, -20) # GWL_EXSTYLE
            style = style | 0x20 | 0x80000 # WS_EX_TRANSPARENT | WS_EX_LAYERED
            windll.user32.SetWindowLongW(hwnd, -20, style)
        except:
            pass
        
    def set_opacity(self, value):
        self.top.attributes("-alpha", value)
    
    def destroy(self):
        self.top.destroy()

class ProfileFrame:
    def __init__(self, notebook, name, monitor_list, on_update, current_state):
        self.frame = ttk.Frame(notebook)
        self.name = name
        self.on_update = on_update # Callback(state, monitor_name)
        self.monitor_list = monitor_list
        
        # State
        self.vars = {}
        
        # Monitor Selector
        ttk.Label(self.frame, text="选择显示器 (Select Monitor):").pack(anchor='w', pady=(10, 5), padx=10)
        self.current_monitor_var = tk.StringVar()
        self.combo_monitors = ttk.Combobox(self.frame, textvariable=self.current_monitor_var, state="readonly")
        self.combo_monitors.pack(fill='x', pady=(0, 15), padx=10)
        self.combo_monitors.bind("<<ComboboxSelected>>", self.on_monitor_changed)
        
        self.monitor_map = {}
        self.populate_monitors()
        
        # Sliders
        self.create_slider("亮度 (Brightness)", "brightness", 0, 255)
        self.create_slider("对比度 (Contrast)", "contrast", 0, 255)
        
        ttk.Separator(self.frame, orient='horizontal').pack(fill='x', pady=10, padx=10)
        
        self.create_slider("红色通道 (Red)", "r_bal", 0, 255)
        self.create_slider("绿色通道 (Green)", "g_bal", 0, 255)
        self.create_slider("蓝色通道 (Blue)", "b_bal", 0, 255)
        
        ttk.Separator(self.frame, orient='horizontal').pack(fill='x', pady=10, padx=10)
        
        self.create_slider("调光器/遮罩 (Dimmer)", "dimmer", 0, 90)
        
        # Grayscale (treated as a boolean parameter, not a global toggle anymore)
        self.gray_var = tk.BooleanVar(value=False)
        self.vars['grayscale'] = self.gray_var
        chk = ttk.Checkbutton(self.frame, text="启用灰度模式 (Grayscale)", variable=self.gray_var, command=self.update_values)
        chk.pack(pady=10, anchor='w', padx=10)
        
        # Actions
        btn_frame = ttk.Frame(self.frame)
        btn_frame.pack(fill='x', pady=10, padx=10)
        
        if name != "Default":
            ttk.Button(btn_frame, text="保存 (Save)", command=self.save_changes).pack(side='right', padx=5)
            ttk.Button(btn_frame, text="删除此场景 (Delete Profile)", command=self.delete_self).pack(side='right')
            ttk.Button(btn_frame, text="绑定快捷键 (Bind Key)", command=self.bind_key).pack(side='right', padx=5)
        else:
            ttk.Button(btn_frame, text="保存 (Save)", command=self.save_changes).pack(side='right', padx=5)
            ttk.Button(btn_frame, text="重置 (Reset)", command=self.reset_defaults).pack(side='right')
            ttk.Button(btn_frame, text="绑定快捷键 (Bind Key)", command=self.bind_key).pack(side='right', padx=5)

        # Init values from current_state
        # current_state is { "monitor_states": {...}, "grayscale": bool, "selected_monitor": ... }
        if current_state:
            # We need to load values for the currently selected monitor (default 0)
            # But wait, monitor combo is at 0.
            # We should set initial values.
            # Let's defer slightly or just call update if we had data.
            # Actually `populate_monitors` sets combo to 0.
            # We need to pull data for monitor 0 from `current_state`.
            
            # But `current_state` structure from main.py refresh_ui_full:
            # it has "monitor_states" dict.
            
            # Let's store the full state locally to handle monitor switching
            self.cached_state = current_state
            
            # Apply initial
            self.load_monitor_data()
            
    def populate_monitors(self):
        values = ["所有屏幕 (All Screens)"]
        self.monitor_map["所有屏幕 (All Screens)"] = None
        for i, m in enumerate(self.monitor_list):
            name = f"显示器 {i+1} ({m['name']})"
            values.append(name)
            self.monitor_map[name] = m['name']
        self.combo_monitors['values'] = values
        self.combo_monitors.current(0)

    def create_slider(self, label, key, min_val, max_val):
        f = ttk.Frame(self.frame)
        f.pack(fill='x', pady=2, padx=10)
        
        ttk.Label(f, text=label, width=20).pack(side='left')
        
        var = tk.DoubleVar(value=128 if key != 'dimmer' else 0)
        self.vars[key] = var
        
        # Sync Entry with Scale
        entry_var = tk.StringVar()
        def update_entry(*args):
            try:
                entry_var.set(str(int(var.get())))
            except:
                pass
        var.trace_add("write", update_entry)
        update_entry() # Init
        
        scale = ttk.Scale(f, from_=min_val, to=max_val, variable=var, command=lambda v: self.update_values())
        scale.pack(side='left', fill='x', expand=True, padx=(0, 5))
        
        def on_entry_change(event=None):
            try:
                val = int(entry_var.get())
                val = max(min_val, min(max_val, val))
                if int(var.get()) != val:
                    var.set(val)
                    self.update_values()
                entry_var.set(str(val))
            except ValueError:
                update_entry() # Revert
        
        entry = ttk.Entry(f, textvariable=entry_var, width=5)
        entry.pack(side='right')
        entry.bind('<Return>', on_entry_change)
        entry.bind('<FocusOut>', on_entry_change)

    def on_monitor_changed(self, event):
        self.load_monitor_data()
        # self.on_update("select_monitor", self.name, self.get_current_monitor()) # Optional: notify main

    def load_monitor_data(self):
        if not hasattr(self, 'cached_state'): return
        
        target = self.get_current_monitor() # Device name or None
        mon_states = self.cached_state.get("monitor_states", {})
        
        # Get data for this monitor
        # Fallback to ALL?
        data = {}
        if target and target in mon_states:
            data = mon_states[target]
        elif "ALL" in mon_states:
            data = mon_states["ALL"]
            
        # "grayscale" is now part of per-monitor data
        # Fallback to False if not present
        if "grayscale" not in data:
            data["grayscale"] = False
        
        self.set_values(data)

    def update_values(self):
        # Collect all values
        data = {
            "brightness": int(self.vars['brightness'].get()),
            "contrast": int(self.vars['contrast'].get()),
            "r": int(self.vars['r_bal'].get()),
            "g": int(self.vars['g_bal'].get()),
            "b": int(self.vars['b_bal'].get()),
            "dimmer": int(self.vars['dimmer'].get()),
            "grayscale": self.gray_var.get(),
            "target_monitor": self.get_current_monitor()
        }
        # Just preview
        self.on_update("preview_values", self.name, data)

    def get_current_monitor(self):
        return self.monitor_map.get(self.current_monitor_var.get())

    def update_state(self, new_state):
        self.cached_state = new_state
        self.load_monitor_data()

    def set_values(self, data):
        # Update UI from data (e.g. when switching monitor)
        if 'brightness' in data: self.vars['brightness'].set(data['brightness'])
        if 'contrast' in data: self.vars['contrast'].set(data['contrast'])
        if 'r' in data: self.vars['r_bal'].set(data['r'])
        if 'g' in data: self.vars['g_bal'].set(data['g'])
        if 'b' in data: self.vars['b_bal'].set(data['b'])
        if 'dimmer' in data: self.vars['dimmer'].set(data['dimmer'])
        if 'grayscale' in data: self.gray_var.set(data['grayscale'])
        
        # If selected_monitor is passed (rarely), update combo?
        # Usually we don't set combo from here unless init.

    def save_changes(self):
        # Explicitly trigger update to main app which handles save
        self.update_values()
        # Main app `on_ui_update_values` calls `save_current_to_profile`
        # But wait, previously we auto-saved on every slide.
        # User wants "Save button" and "Must click save to keep".
        # This implies we should NOT auto-save on slide?
        # If we don't auto-save on slide, we still need to apply to screen?
        # Yes, screen should change, but config on disk (and profile memory) should not update until Save.
        
        # So `update_values` should apply to screen (preview) but not save.
        # `save_changes` should commit to profile storage.
        
        # We need a new action "save_profile_data"
        self.on_update("save_profile_data", self.name, None)

    def delete_self(self):
        self.on_update("delete", self.name, None)

    def bind_key(self):
        self.on_update("bind_key", self.name, None)

    def reset_defaults(self):
        self.on_update("reset", self.name, None)


class AppGUI:
    def __init__(self, root, on_action, current_config, monitor_list):
        self.root = root
        self.root.title("Screen Tuner (屏幕调节器)")
        self.root.geometry("450x650") 
        self.root.resizable(False, False)
        
        self.on_action = on_action # Unified callback: (action, profile_name, data)
        self.monitor_list = monitor_list
        self.profile_frames = {}
        
        style = ttk.Style()
        style.theme_use('clam')
        
        # Top Controls
        top_frame = ttk.Frame(root, padding=5)
        top_frame.pack(fill='x')
        
        ttk.Button(top_frame, text="新建场景 (+ New Tab)", command=self.new_profile).pack(side='left')
        
        # Reset Hotkey Display (Label only)
        self.reset_hotkey_var = tk.StringVar(value="重置键: 无")
        lbl_reset_hk = ttk.Label(top_frame, textvariable=self.reset_hotkey_var)
        lbl_reset_hk.pack(side='right', padx=10)
        
        # Notebook
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill='both', expand=True, padx=5, pady=5)
        self.notebook.bind("<<NotebookTabChanged>>", self.on_tab_changed)
        
        # Tray
        btn_hide = ttk.Button(root, text="最小化到托盘 (Hide to Tray)", command=self.root.withdraw)
        btn_hide.pack(fill='x', pady=5, padx=5)
        
        # Global click handler to clear focus from Entry widgets
        self.root.bind_all("<Button-1>", self.on_global_click)

    def on_global_click(self, event):
        try:
            widget = event.widget
            cls = widget.winfo_class()
            # If clicked on a non-interactive widget (background), clear focus
            if cls in ("Frame", "TFrame", "Label", "TLabel", "Labelframe", "TLabelframe", "TSeparator", "TNotebook"):
                self.root.focus_set()
        except:
            pass

    def refresh_profiles(self, profiles_data, current_profile):
        # profiles_data: dict of profile names -> data
        # Create tabs for missing
        # Remove tabs for deleted
        
        # Existing names
        existing = set(self.profile_frames.keys())
        incoming = set(profiles_data.keys())
        
        # Remove deleted
        for name in existing - incoming:
            p = self.profile_frames[name]
            self.notebook.forget(p.frame)
            p.frame.destroy()
            del self.profile_frames[name]
            
        # Add new
        # Sort? Default first.
        sorted_names = sorted(list(incoming), key=lambda x: 0 if x == "Default" else 1)
        
        for name in sorted_names:
            if name not in self.profile_frames:
                pf = ProfileFrame(self.notebook, name, self.monitor_list, self.on_action, profiles_data[name])
                self.profile_frames[name] = pf
                self.notebook.add(pf.frame, text=name)
                
        # Select current
        if current_profile in self.profile_frames:
            self.notebook.select(self.profile_frames[current_profile].frame)

    def on_tab_changed(self, event):
        # Notify main to switch active profile
        selected = self.notebook.select()
        if selected:
            # Find name
            for name, pf in self.profile_frames.items():
                if str(pf.frame) == selected:
                    self.on_action("switch_profile", name, None)
                    break

    def set_selected_profile(self, name):
        if name in self.profile_frames:
            self.notebook.select(self.profile_frames[name].frame)

    def set_selected_monitor(self, device_name):
        # Delegate to active profile
        selected = self.notebook.select()
        if selected:
            for name, pf in self.profile_frames.items():
                if str(pf.frame) == selected:
                    self.set_monitor_selection(name, device_name)
                    break

    def set_monitor_selection(self, name, device_name):
        if name in self.profile_frames:
            # Map device name back to display name
            pf = self.profile_frames[name]
            # ... logic to set combo ...
            for disp, dev in pf.monitor_map.items():
                if dev == device_name:
                    pf.combo_monitors.set(disp)
                    return
            if device_name is None:
                pf.combo_monitors.current(0)

    def new_profile(self):
        name = simpledialog.askstring("新建场景", "场景名称 (Profile Name):", parent=self.root)
        if name:
            self.on_action("create_profile", name, None)

    def change_reset_hotkey(self):
        self.on_action("change_reset_hotkey", None, None)

    def update_reset_hotkey_label(self, hotkey):
        self.reset_hotkey_var.set(f"重置键: {hotkey}")

    def update_profile_ui(self, name, profile_data):
        if name in self.profile_frames:
            self.profile_frames[name].update_state(profile_data)

    def show_key_capture_dialog(self, title, callback):
        dialog = tk.Toplevel(self.root)
        dialog.title("输入快捷键")
        dialog.geometry("300x150")
        
        lbl = ttk.Label(dialog, text=title + "\n(请按下按键 / Press Key)")
        lbl.pack(expand=True)
        
        import threading
        def wait():
            try:
                hk = keyboard.read_hotkey(suppress=False)
                self.root.after(0, lambda: finish(hk))
            except:
                pass
        
        def finish(hk):
            dialog.destroy()
            if callback:
                callback(hk)
        
        threading.Thread(target=wait, daemon=True).start()
