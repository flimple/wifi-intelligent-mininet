# UI redesign (branch `ui/redesign`)

One design system for the editor (`custom_edit.py`), the simulator viewer
(`custom_gui.py`) and the launcher (`launcher.py`). Written on the D2 PC
outside the device split, at the user's request; the merger merges it after
D1 and D2 (see "Merging" below).

## What changed

| Area | Where | What you see |
|---|---|---|
| Palette | `libs/ui_kit.py` `THEMES` (used by `ui_common.C`) | One light and one dark palette for all three apps: flat surfaces, 1 px borders, one blue accent, readable contrast (checked in `tests/test_ui_kit.py`) |
| Title bar | `ui_kit.TitleBar` | VS Code style: app icon, the menus (File, Edit...), a command centre (title + "search or type what you want"), window buttons; square corners. Windows: caption bits + DWM "do not round"; Linux X11 / XWayland: `_MOTIF_WM_HINTS`. Falls back to the system bar when that fails. Settings > Window & GPU > title bar: custom / system (restart) |
| Motion | `ui_kit.Motion`, `Tween`, `smooth_camera`, `slide_open`, `fade_in`, `color_to` | Eased camera glides (fit, top / 3D view, go to), ribbon collapse slides, windows and tooltips fade in, hover colours fade. Tweens never run faster than a frame can be drawn |
| Instant mode | Settings > Motion > animations (both apps, shared in `~/.config/mininet_custom_ui.json`), or type "disable animations" in Ctrl+K | Every transition jumps to its end |
| Feedback | `ui_kit.flat_button`, `hoverable`, `Toasts` | Flat square buttons with hover / press states, toasts for saves, actions and errors |
| Icons | `ui_kit.icon` (Pillow, 4x supersampled), `ui_common.draw_icon` | Crisp toolbar / title-bar glyphs that follow the theme; new square-cut device icons (AP with antennas and LEDs, laptop station, switch with ports...) |
| Workflow guide | `ui_kit.Guide`, `editor_steps`, `viewer_steps` | A strip under the ribbon says what to do next ("place an access point", "2 stations out of range", "APs not cabled: Auto-configure", "unsaved changes", "ready: run it") with a **Do it** button. Settings > Motion > Next-step guide |
| Smart command palette | `ui_kit.parse_intent`, `Editor.run_intent`, `_Window.intents` | Ctrl+K (or the title-bar command centre) understands plain requests: "add 3 stations", "connect sta1 to ap2", "move sta1 to 10 5", "go to h1", "delete ap3", "dark mode", "fix everything", "top view", "save"... listed first as "Do: ..." |
| ttk widgets | `ui_common.style_ttk` | Dialogs, tables, tabs and entries in the same flat, square style |
| CPU / RAM | `custom_gui._Window.tick`, `ui_kit.Tween`, `Perf.hold` | The viewer ticks at 4 Hz when nothing moves and ~1.7 Hz in the background instead of 12-30 fps; camera glides don't push auto-quality down; icons are cached once per colour |
| GPU | `libs/gl_view.py` | GPU view window (OpenGL through pyopengltk): devices, links, 3D walls, ranges, heatmaps, same camera as the canvas (one 4x4 matrix, tested against `project()`). Editor: Settings > Window & GPU > 3D view: GPU preview. Viewer: Settings > Window & GPU > GPU view, with "Pause canvas" so the CPU stops drawing while the GPU does |
| Launcher | `launcher.py` | Same palette (built from `ui_kit.THEMES`), same title bar, fading tiles |

## Dependencies

`install_deps.sh`: `python3-opengl libgl1-mesa-dri libglx-mesa0 mesa-utils`
(apt) and `pyopengltk` (pip, not packaged by Ubuntu). `glxinfo -B` shows
the renderer. The editor build bundles PyOpenGL 3.1.10 and pyopengltk 0.0.4.
Without them the GPU view says why and the canvas stays.

## Limits

- Windows Tk draws stipple fills solid, so translucent range fills hide
  floor plans there (Linux draws them translucent).
- The GPU view has no text labels or editing handles yet: it is a view;
  editing stays on the canvas.
- Custom title bar on X11 depends on the window manager honouring Motif
  hints (GNOME, KDE, Xfce do); otherwise pick "System".

## Merging

`ui/redesign` was cut from `device/D2` and already contains `device/D1` (as
of 8dcb73d) merged cleanly, so merging it last (after D1 and D2) only brings
the UI changes. Files touched outside the devices' own paths: `ui_common.py`,
`ui_kit.py` (new), `gl_view.py` (new), `install_deps.sh`, `launcher.py` (D1),
`custom_gui.py` (D1), `custom_edit.py` (regions D2.model / D2.editor only),
`build/editor/build_linux.sh`, `tests/test_ui_kit.py` (new), this file.
