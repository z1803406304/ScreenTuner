import tkinter as tk
from tkinter import messagebox
import gui
import utils
import keyboard
import json
import os
import pystray
from PIL import Image, ImageDraw
import threading
import sys
import time
import copy

def get_config_path():
    if getattr(sys, 'frozen', False):
        # If running as compiled exe, use the exe directory
        base_path = os.path.dirname(sys.executable)
    else:
        # If running as script, use current directory
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, "config.json")

CONFIG_FILE = get_config_path()

class ScreenTunerApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        
        # Get Monitors
        self.monitors = utils.get_monitors()
        
        # Default state structure
        self.default_monitor_state = {
            "brightness": 128,
            "contrast": 128,
            "r": 128,
            "g": 128,
            "b": 128,
            "dimmer": 0,
            "grayscale": False
        }
        
        # Global State
        self.global_state = {
            "hotkeys": {
                "inc_brightness": "ctrl+alt+up",
                "dec_brightness": "ctrl+alt+down",
                "toggle_grayscale": "ctrl+alt+g",
                "reset": "ctrl+alt+r"
            },
            "profiles": {}, # Name -> {monitor_states, global_state (subset), hotkey}
            "current_profile": "Default"
        }
        
        # Per-Monitor State
        self.monitor_states = {
            "ALL": self.default_monitor_state.copy()
        }
        
        # Initialize states and overlays
        self.overlays = {} # device_name -> OverlayWindow
        
        for m in self.monitors:
            name = m['name']
            self.monitor_states[name] = self.default_monitor_state.copy()
            if 'rect' in m:
                self.overlays[name] = gui.OverlayWindow(self.root, m['rect'])
            
        self.load_config()
        
        # Ensure Default Profile exists
        if "Default" not in self.global_state["profiles"]:
            self.save_current_as_profile("Default")

        # UI action handler
        def ui_action(action, *args):
            if action == "update_values":
                # args: (profile_name, data)
                self.on_ui_update_values(args[0], args[1])
            elif action == "select_monitor":
                # args: (profile_name, device_name)
                # We track selection per profile if needed, but for now just ignore
                pass
            elif action == "switch_profile":
                name = args[0]
                if name != self.global_state["current_profile"]:
                    self.load_profile(name)
            elif action == "create_profile":
                self.on_profile_action("create", args[0])
            elif action == "delete":
                self.on_profile_action("delete", args[0])
            elif action == "bind_key":
                self.on_bind_key_request(args[0])
            elif action == "reset":
                self.reset_settings() 
            elif action == "save_profile_data":
                # Explicit save request from UI (Save button)
                self.save_current_to_profile()
            elif action == "preview_values":
                # Update live state and screen, but DO NOT save to disk
                self.on_ui_preview_values(args[0], args[1])

        self.ui = gui.AppGUI(self.root, 
                             ui_action, 
                             self.global_state,
                             self.monitors)
        
        # Apply initial state via root.after to prevent startup freeze
        # Defer Overlay sync to allow window creation
        self.root.after(200, self.init_app_state)
        
        # Setup Tray
        self.setup_tray()

    def init_app_state(self):
        # Apply Gamma (Threaded)
        threading.Thread(target=self.apply_gamma_worker, daemon=True).start()
        
        # Apply Overlay (Main Thread, safe now that windows exist)
        self.apply_overlay_sync()
        
        # Refresh UI
        self.refresh_ui_full()
        
        # Init reset label
        hk = self.global_state["hotkeys"].get("reset", "无")
        self.ui.update_reset_hotkey_label(hk)
        
        # Setup Hotkeys
        threading.Thread(target=self.setup_hotkeys, daemon=True).start()

    def change_reset_hotkey_dialog(self):
        # We need a simple dialog to capture key.
        # Let's reuse the logic from profile hotkey binding but for reset key.
        # Since we need UI interaction, we can ask GUI to show capture dialog.
        # Actually we can add `show_capture_dialog` to AppGUI.
        # But for now let's implement a simple one here or add to GUI.
        
        # We'll add a helper in AppGUI for generic key capture
        self.ui.show_key_capture_dialog("按下新的重置快捷键...", self.set_reset_hotkey)

    def set_reset_hotkey(self, key):
        if not key: return
        self.global_state["hotkeys"]["reset"] = key
        self.setup_hotkeys()
        self.save_config()
        self.ui.update_reset_hotkey_label(key)

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    if "global" in loaded:
                        g = loaded["global"]
                        if "hotkeys" in g:
                            self.global_state["hotkeys"].update(g["hotkeys"])
                        if "profiles" in g:
                            self.global_state["profiles"] = g["profiles"]
                        if "current_profile" in g:
                            self.global_state["current_profile"] = g["current_profile"]
                            
                    if "monitors" in loaded:
                        for k, v in loaded["monitors"].items():
                            if k in self.monitor_states:
                                self.monitor_states[k].update(v)
            except Exception:
                pass

    def save_config(self):
        data = {
            "global": self.global_state,
            "monitors": self.monitor_states
        }
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def refresh_ui_full(self):
        ui_data = {}
        for name, p in self.global_state["profiles"].items():
            if name == self.global_state["current_profile"]:
                # Use live data
                live_p = p.copy()
                live_p["monitor_states"] = self.monitor_states
                ui_data[name] = live_p
            else:
                ui_data[name] = p
        
        self.ui.refresh_profiles(ui_data, self.global_state["current_profile"])
        
        # Update reset label
        hk = self.global_state["hotkeys"].get("reset", "无")
        self.ui.update_reset_hotkey_label(hk)
        
        # Force update all profiles with latest data
        # AppGUI expects full profile structure, we need to ensure 'monitor_states' is correct
        # ui_data already has 'monitor_states' merged for current profile.
        for name, p_data in ui_data.items():
             self.ui.update_profile_ui(name, p_data)

    def on_ui_preview_values(self, profile_name, data):
        # Same logic as update but WITHOUT saving
        if profile_name != self.global_state["current_profile"]:
            return
            
        target = data["target_monitor"] 
        
        new_vals = {
            "brightness": data["brightness"],
            "contrast": data["contrast"],
            "r": data["r"],
            "g": data["g"],
            "b": data["b"],
            "dimmer": data["dimmer"],
            "grayscale": data["grayscale"]
        }
        
        if target:
            if target in self.monitor_states:
                self.monitor_states[target].update(new_vals)
        else:
            self.monitor_states["ALL"].update(new_vals)
            for m in self.monitors:
                self.monitor_states[m['name']].update(new_vals)
        
        # Apply
        # 1. Gamma Update (Threaded)
        if not hasattr(self, 'gamma_update_pending'):
            self.gamma_update_pending = False
            
        if not self.gamma_update_pending:
            self.gamma_update_pending = True
            threading.Thread(target=self.apply_gamma_worker, daemon=True).start()
            
        # 2. Overlay Update (Main Thread - fast)
        self.apply_overlay_sync()

    def on_ui_update_values(self, profile_name, data):
        # Legacy method, now replaced by preview + explicit save
        pass
        
    def save_current_to_profile(self):
        name = self.global_state["current_profile"]
        if name in self.global_state["profiles"]:
            # Update storage
            self.global_state["profiles"][name]["monitor_states"] = copy.deepcopy(self.monitor_states)
            self.save_config()

    def on_bind_key_request(self, profile_name):
        # Launch hotkey binding dialog via GUI helper
        def callback(key):
            if not key: return
            if profile_name in self.global_state["profiles"]:
                self.global_state["profiles"][profile_name]["hotkey"] = key
                self.save_config()
                self.setup_hotkeys()
                messagebox.showinfo("提示", f"场景 '{profile_name}' 快捷键已绑定为: {key}")
        
        self.ui.show_key_capture_dialog(f"为 '{profile_name}' 绑定快捷键", callback)

    def on_profile_action(self, action, *args):
        if action == "create":
            name = args[0]
            self.save_current_as_profile(name)
            self.refresh_ui_full()
        elif action == "delete":
            name = args[0]
            if name in self.global_state["profiles"]:
                del self.global_state["profiles"][name]
                if self.global_state["current_profile"] == name:
                    self.load_profile("Default")
                else:
                    self.refresh_ui_full()
                self.save_config()

    def save_current_as_profile(self, name):
        profile_data = {
            "monitor_states": copy.deepcopy(self.monitor_states),
            "hotkey": "None"
        }
        self.global_state["profiles"][name] = profile_data
        self.global_state["current_profile"] = name
        self.save_config()

    def load_profile(self, name):
        if name in self.global_state["profiles"]:
            p = self.global_state["profiles"][name]
            
            # Restore states
            saved_monitors = p["monitor_states"]
            for k in self.monitor_states:
                if k in saved_monitors:
                    self.monitor_states[k] = saved_monitors[k].copy()
            
            self.global_state["current_profile"] = name
            
            self.apply_all_states()
            self.refresh_ui_full()
            self.save_config()

    def apply_gamma_worker(self):
        try:
            # Copy state to avoid race condition during iteration
            mon_states = copy.deepcopy(self.monitor_states)
            
            for m in self.monitors:
                name = m['name']
                s = mon_states.get(name, mon_states["ALL"])
                utils.set_gamma(s["brightness"], s["contrast"], s["r"], s["g"], s["b"], name)
        except Exception as e:
            print(f"Gamma Error: {e}")
        finally:
            self.gamma_update_pending = False

    def apply_overlay_sync(self):
        any_grayscale = False
        for m in self.monitors:
            name = m['name']
            s = self.monitor_states.get(name, self.monitor_states["ALL"])
            if name in self.overlays:
                self.overlays[name].set_opacity(s["dimmer"] / 100.0)
            if s.get("grayscale", False):
                any_grayscale = True
        
        # Apply global grayscale if ANY monitor requests it (limitation of Windows API)
        # Must be called from Main Thread
        utils.set_grayscale_active(any_grayscale)

    def apply_all_states(self):
        # Legacy wrapper for full apply (e.g. startup)
        # Can be called from thread or main.
        # If called from thread, must schedule overlay to main.
        if threading.current_thread() is threading.main_thread():
            self.apply_overlay_sync()
            threading.Thread(target=self.apply_gamma_worker, daemon=True).start()
        else:
            self.apply_gamma_worker()
            self.root.after(0, self.apply_overlay_sync)

    def save_hotkey(self, new_hotkeys):
        self.global_state["hotkeys"] = new_hotkeys
        self.setup_hotkeys()
        self.save_config()
        
    def setup_hotkeys(self):
        try:
            keyboard.unhook_all()
        except:
            pass

        hk = self.global_state["hotkeys"]
        try:
            if hk["inc_brightness"]: keyboard.add_hotkey(hk["inc_brightness"], lambda: self.adjust_brightness(10))
            if hk["dec_brightness"]: keyboard.add_hotkey(hk["dec_brightness"], lambda: self.adjust_brightness(-10))
            if hk["toggle_grayscale"]: keyboard.add_hotkey(hk["toggle_grayscale"], self.toggle_grayscale)
            if hk["reset"]: keyboard.add_hotkey(hk["reset"], self.reset_settings)
        except Exception as e:
            print(f"Hotkey Error: {e}")

        for name, p in self.global_state["profiles"].items():
            phk = p.get("hotkey")
            if phk and phk != "None":
                try:
                    keyboard.add_hotkey(phk, lambda n=name: self.load_profile(n))
                except Exception as e:
                    print(f"Profile Hotkey Error ({name}): {e}")

    def adjust_brightness(self, delta):
        s = self.monitor_states["ALL"]
        val = s["brightness"] + delta
        val = max(0, min(255, val))
        s["brightness"] = val
        
        for m in self.monitors:
            self.monitor_states[m['name']]["brightness"] = val
            
        threading.Thread(target=self.apply_all_states, daemon=True).start()
        # self.save_current_to_profile() # Disabled auto-save
        self.root.after(0, self.refresh_ui_full) # Sync UI sliders

    def toggle_grayscale(self):
        self.global_state["grayscale"] = not self.global_state["grayscale"]
        utils.set_grayscale_active(self.global_state["grayscale"])
        # self.save_current_to_profile() # Disabled auto-save
        self.root.after(0, self.refresh_ui_full)

    def reset_settings(self):
        self.global_state["grayscale"] = False
        for k in self.monitor_states:
            self.monitor_states[k] = self.default_monitor_state.copy()
        threading.Thread(target=self.apply_all_states, daemon=True).start()
        # self.save_current_to_profile() # Disabled auto-save
        self.root.after(0, self.refresh_ui_full)

    def setup_tray(self):
        image = Image.new('RGB', (64, 64), color = (73, 109, 137))
        d = ImageDraw.Draw(image)
        d.rectangle([16,16,48,48], fill=(255,255,255))
        
        menu = pystray.Menu(
            pystray.MenuItem("显示 (Show)", self.show_window),
            pystray.MenuItem("退出 (Exit)", self.quit_app)
        )
        
        self.icon = pystray.Icon("ScreenTuner", image, "Screen Tuner", menu)
        threading.Thread(target=self.icon.run, daemon=True).start()

    def hide_window(self):
        self.root.withdraw()

    def show_window(self, icon, item):
        self.root.after(0, self.root.deiconify)

    def quit_app(self, icon, item):
        self.icon.stop()
        self.root.after(0, self.root.destroy)
        sys.exit()

    def run(self):
        self.root.mainloop()

if __name__ == "__main__":
    app = ScreenTunerApp()
    app.run()
