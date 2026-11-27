"""Daftar's window: pick a folder, preview, sort, undo."""

import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, __version__, history, learning, ocr
from . import settings as S
from . import winshell
from .doctypes import DOC_TYPES
from .planner import Planner
from .watch import Watcher

STATUS_TEXT = {"sure": "✓  Ready", "not_sure": "?  Not sure", "duplicate": "⧉  Copy",
               "skip": "–  Left alone", "keep": "–  Won't move"}
COLORS = {"sure": "#1f7a3a", "not_sure": "#a35a00", "duplicate": "#5b5b7a",
          "skip": "#8a8a8a", "keep": "#8a8a8a"}
FONT = "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"


class App:
    def __init__(self, root, start_folder=None, background=False):
        self.root = root
        self.cfg = S.load()
        self.items = []
        self.by_iid = {}
        self.q = queue.Queue()
        self.planner = None
        self.watcher = None
        self.tray = None
        self.busy = False

        root.title(f"{APP_NAME} — tidy your files")
        root.geometry("1100x700")
        root.minsize(860, 520)
        self._style()
        self._menu()
        self._layout()
        self.folder.set(start_folder or S.downloads_folder())
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(120, self._poll)
        if self.cfg.get("auto_sort"):
            self.toggle_auto(True)
        if background:
            root.withdraw()
            self._ensure_tray()
        elif start_folder:
            root.after(300, self.scan)

    # ------------------------------------------------------------ layout

    def _style(self):
        st = ttk.Style()
        if "vista" in st.theme_names():
            st.theme_use("vista")
        st.configure("Title.TLabel", font=(FONT, 15, "bold"))
        st.configure("Sub.TLabel", font=(FONT, 10), foreground="#555")
        st.configure("Why.TLabel", font=(FONT, 10, "bold"))
        st.configure("Treeview", rowheight=26, font=(FONT, 10))
        st.configure("Treeview.Heading", font=(FONT, 10, "bold"))
        st.configure("Big.TButton", font=(FONT, 10, "bold"), padding=(14, 6))

    def _menu(self):
        m = tk.Menu(self.root)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="Choose folder…", command=self.choose)
        f.add_command(label="Scan Downloads", command=lambda: (self.folder.set(S.downloads_folder()), self.scan()))
        f.add_separator()
        f.add_command(label="Quit", command=self.quit)
        m.add_cascade(label="File", menu=f)
        t = tk.Menu(m, tearoff=0)
        t.add_command(label="Settings…", command=self.open_settings)
        t.add_command(label="History and undo…", command=self.open_history)
        m.add_cascade(label="Tools", menu=t)
        h = tk.Menu(m, tearoff=0)
        h.add_command(label="About Daftar", command=self.about)
        m.add_cascade(label="Help", menu=h)
        self.root.config(menu=m)

    def _layout(self):
        pad = {"padx": 14}
        top = ttk.Frame(self.root)
        top.pack(fill="x", pady=(12, 4), **pad)
        ttk.Label(top, text="Tidy up a folder", style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="Daftar reads each file, gives it a clear name and files it. "
                            "Nothing moves until you press Sort, and every move can be undone.",
                  style="Sub.TLabel").pack(anchor="w")

        row = ttk.Frame(self.root)
        row.pack(fill="x", pady=8, **pad)
        self.folder = tk.StringVar()
        ttk.Entry(row, textvariable=self.folder, font=(FONT, 10)).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Choose…", command=self.choose).pack(side="left", padx=6)
        self.scan_btn = ttk.Button(row, text="Scan folder", style="Big.TButton", command=self.scan)
        self.scan_btn.pack(side="left")

        prog = ttk.Frame(self.root)
        prog.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(prog, mode="determinate")
        self.progress.pack(fill="x")
        self.status = tk.StringVar(value="Choose a folder and press Scan folder.")
        ttk.Label(prog, textvariable=self.status, style="Sub.TLabel").pack(anchor="w", pady=(2, 0))

        panes = ttk.PanedWindow(self.root, orient="vertical")
        panes.pack(fill="both", expand=True, pady=6, **pad)

        tf = ttk.Frame(panes)
        cols = ("status", "now", "new", "where")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="extended")
        for c, label, w in zip(cols, ("Status", "Now called", "New name", "Goes to"), (110, 260, 340, 300)):
            self.tree.heading(c, text=label)
            self.tree.column(c, width=w, anchor="w", stretch=c != "status")
        for k, color in COLORS.items():
            self.tree.tag_configure(k, foreground=color)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.show_why)
        self.tree.bind("<Button-3>", self.row_menu)
        self.tree.bind("<Double-1>", lambda e: self._open_selected())
        panes.add(tf, weight=4)

        wf = ttk.Frame(panes)
        ttk.Label(wf, text="Why this name?", style="Why.TLabel").pack(anchor="w")
        self.why = tk.Text(wf, height=8, wrap="word", font=(FONT, 10), relief="flat",
                           background="#f6f6f8", padx=8, pady=6)
        self.why.pack(fill="both", expand=True)
        self.why.insert("1.0", "Select a file to see what Daftar read in it and how it chose the name.")
        self.why.configure(state="disabled")
        panes.add(wf, weight=1)

        opts = ttk.Frame(self.root)
        opts.pack(fill="x", **pad)
        self.move_unsure = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Put ‘Not sure’ files in a _Not sure folder to check later",
                        variable=self.move_unsure, command=self._update_summary).pack(side="left")
        self.auto_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Auto-sort new downloads", variable=self.auto_var,
                        command=lambda: self.toggle_auto(self.auto_var.get())).pack(side="left", padx=18)

        bottom = ttk.Frame(self.root)
        bottom.pack(fill="x", pady=(6, 12), **pad)
        self.summary = tk.StringVar()
        ttk.Label(bottom, textvariable=self.summary, style="Sub.TLabel").pack(side="left")
        self.sort_btn = ttk.Button(bottom, text="Sort files", style="Big.TButton",
                                   command=self.apply, state="disabled")
        self.sort_btn.pack(side="right")
        ttk.Button(bottom, text="Undo last sort", command=self.undo).pack(side="right", padx=6)

    # ---------------------------------------------------------- scanning

    def choose(self):
        d = filedialog.askdirectory(initialdir=self.folder.get() or S.downloads_folder())
        if d:
            self.folder.set(os.path.normpath(d))
            self.scan()

    def scan(self):
        if self.busy:
            return
        folder = self.folder.get().strip().strip('"')
        if not os.path.isdir(folder):
            messagebox.showerror(APP_NAME, f"That folder doesn't exist:\n{folder}")
            return
        from .safety import is_project_folder
        if is_project_folder(folder):
            messagebox.showinfo(APP_NAME, "This looks like a code project or app folder. "
                                          "Daftar leaves those alone so nothing breaks.")
            return
        self.busy = True
        self.scan_btn.configure(state="disabled")
        self.sort_btn.configure(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.status.set("Getting ready…")

        def work():
            try:
                if self.planner is None:
                    self.planner = Planner(self.cfg)
                items = self.planner.plan_folder(
                    folder, progress=lambda i, n, name: self.q.put(("progress", i, n, name)))
                self.q.put(("planned", folder, items))
            except Exception as e:
                self.q.put(("error", f"Could not scan the folder: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "progress":
                    _, i, n, name = msg
                    self.progress.configure(maximum=max(n, 1), value=i)
                    self.status.set(f"Reading {i + 1 if i < n else n} of {n}: {name}" if name else "Done reading.")
                elif kind == "planned":
                    self._show_plan(msg[1], msg[2])
                elif kind == "error":
                    self.busy = False
                    self.scan_btn.configure(state="normal")
                    self.status.set(msg[1])
                    messagebox.showerror(APP_NAME, msg[1])
                elif kind == "auto":
                    done, folder = msg[1], msg[2]
                    names = ", ".join(i.new_name for i in done[:3]) + ("…" if len(done) > 3 else "")
                    text = f"Auto-sorted {len(done)} new file(s) at {datetime.now():%H:%M}: {names}"
                    self.status.set(text)
                    self._notify(text)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _show_plan(self, folder, items):
        self.busy = False
        self.scan_btn.configure(state="normal")
        self.items, self.by_iid, self.root_folder = items, {}, folder
        order = {"sure": 0, "not_sure": 1, "duplicate": 2, "keep": 3, "skip": 4}
        for it in sorted(items, key=lambda i: (order[i.status], i.category, i.name.lower())):
            iid = self.tree.insert("", "end", values=self._row(it), tags=(it.status,))
            self.by_iid[iid] = it
        self._update_summary()
        ai = self.planner.ai_status if self.planner else "off"
        self.status.set(f"Read {len(items)} file(s). OCR: {ocr.backend_name()}. Local AI: {ai}. "
                        "Nothing has moved yet.")

    def _row(self, it):
        if it.status in ("skip", "keep"):
            where = it.reason
            new = it.name
        else:
            where = os.path.relpath(os.path.dirname(it.dst), self.root_folder)
            where = "" if where == "." else where
            new = it.new_name if it.status != "not_sure" else f"{it.name}  (guess: {it.proposed_name})" \
                if it.proposed_name else it.name
        return (STATUS_TEXT[it.status], it.name, new, where)

    def _update_summary(self):
        c = {k: sum(1 for i in self.items if i.status == k) for k in STATUS_TEXT}
        self.summary.set(f"{c['sure']} ready to sort  ·  {c['not_sure']} not sure  ·  "
                         f"{c['duplicate']} {'copy' if c['duplicate'] == 1 else 'copies'}  ·  "
                         f"{c['skip'] + c['keep']} left alone")
        movable = c["sure"] + c["duplicate"] + (c["not_sure"] if self.move_unsure.get() else 0)
        self.sort_btn.configure(state="normal" if movable else "disabled",
                                text=f"Sort {movable} file(s)" if movable else "Sort files")

    # -------------------------------------------------------------- rows

    def _selected(self):
        return [self.by_iid[i] for i in self.tree.selection() if i in self.by_iid]

    def show_why(self, _=None):
        sel = self._selected()
        if not sel:
            return
        it = sel[0]
        lines = [f"{it.name}  →  {it.new_name if it.status != 'not_sure' else it.name}", ""]
        lines += it.why or [it.reason]
        if it.status == "not_sure":
            lines += ["", "Right-click the file and choose ‘This is a…’ to file it. "
                          "Daftar will learn from your answer."]
        self.why.configure(state="normal")
        self.why.delete("1.0", "end")
        self.why.insert("1.0", "\n".join(lines))
        self.why.configure(state="disabled")

    def row_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        m = tk.Menu(self.root, tearoff=0)
        types = tk.Menu(m, tearoff=0)
        for t in DOC_TYPES:
            types.add_command(label=t.label if t.key != "education" else "Certificate / Marksheet",
                              command=lambda k=t.key: self.correct(k))
        types.add_separator()
        types.add_command(label="Just a document", command=lambda: self.correct("other"))
        m.add_cascade(label="This is a…", menu=types)
        m.add_command(label="Don't move this file", command=self.keep)
        m.add_separator()
        m.add_command(label="Open", command=self._open_selected)
        m.add_command(label="Show in folder", command=lambda: [winshell.show_in_folder(i.src) for i in self._selected()[:1]])
        m.tk_popup(event.x_root, event.y_root)

    def _open_selected(self):
        for it in self._selected()[:1]:
            try:
                winshell.open_file(it.src)
            except Exception as e:
                messagebox.showerror(APP_NAME, str(e))

    def correct(self, key):
        for iid in self.tree.selection():
            it = self.by_iid.get(iid)
            if not it or it.status == "skip":
                continue
            if it.text:
                learning.add(key, it.text)
            new = self.planner.plan_file(it.src, self.root_folder, force_type=key)
            self.items[self.items.index(it)] = new
            self.by_iid[iid] = new
            self.tree.item(iid, values=self._row(new), tags=(new.status,))
        self.planner = None          # rebuild so the next scan uses what it learned
        self._update_summary()
        self.show_why()

    def keep(self):
        for iid in self.tree.selection():
            it = self.by_iid.get(iid)
            if it:
                it.status, it.reason = "keep", "you chose not to move it"
                self.tree.item(iid, values=self._row(it), tags=("keep",))
        self._update_summary()

    # ------------------------------------------------------ apply / undo

    def apply(self):
        todo = [i for i in self.items if i.status in ("sure", "duplicate")
                or (i.status == "not_sure" and self.move_unsure.get())]
        if not todo:
            return
        batch, done, failed = history.apply(todo)
        msg = f"Sorted {len(done)} file(s)."
        if failed:
            msg += "\n\nThese could not be moved (they may be open in another app):\n" + \
                   "\n".join(f"• {i.name}: {e}" for i, e in failed[:10])
        msg += "\n\nChanged your mind? Press ‘Undo last sort’."
        self.tree.delete(*self.tree.get_children())
        self.items = []
        self._update_summary()
        self.status.set(f"Sorted {len(done)} file(s) in {self.root_folder}.")
        messagebox.showinfo(APP_NAME, msg)

    def undo(self):
        b = history.last_undoable()
        if not b:
            messagebox.showinfo(APP_NAME, "There is nothing to undo.")
            return
        when = datetime.fromtimestamp(b["time"]).strftime("%d %b, %H:%M")
        if not messagebox.askyesno(APP_NAME, f"Put back the {len(b['moves'])} file(s) from the "
                                             f"{b['label'].lower()} at {when}?"):
            return
        n, problems = history.undo(b["id"])
        msg = f"Put back {n} file(s)."
        if problems:
            msg += "\n\n" + "\n".join(problems[:10])
        self.status.set(msg.splitlines()[0])
        messagebox.showinfo(APP_NAME, msg)
        if self.items:
            self.scan()

    # --------------------------------------------------------- auto-sort

    def toggle_auto(self, on):
        self.auto_var.set(on)
        self.cfg["auto_sort"] = on
        S.save(self.cfg)
        if on:
            folders = self.cfg.get("watch_folders") or [S.downloads_folder()]
            self.watcher = Watcher(folders, self.cfg,
                                   on_sorted=lambda done, f: self.q.put(("auto", done, f)))
            self.watcher.start()
            self.status.set(f"Auto-sort is on for {', '.join(folders)}. New files that Daftar is "
                            "sure about are filed automatically.")
        elif self.watcher:
            self.watcher.stop()
            self.watcher = None
            self.status.set("Auto-sort is off.")

    # ------------------------------------------------------- tray / close

    def _ensure_tray(self):
        if self.tray is not None:
            return True
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception:
            return False
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((6, 14, 58, 54), 8, fill=(196, 140, 40))
        d.rounded_rectangle((6, 8, 30, 20), 4, fill=(196, 140, 40))
        d.rectangle((14, 28, 50, 32), fill="white")
        d.rectangle((14, 38, 42, 42), fill="white")

        def show(icon=None, item=None):
            self.root.after(0, lambda: (self.root.deiconify(), self.root.lift()))

        def sort_downloads(icon=None, item=None):
            self.root.after(0, lambda: (self.folder.set(S.downloads_folder()), show(), self.scan()))

        menu = pystray.Menu(
            pystray.MenuItem("Open Daftar", show, default=True),
            pystray.MenuItem("Sort Downloads now", sort_downloads),
            pystray.MenuItem("Undo last sort", lambda i, it: self.root.after(0, lambda: (show(), self.undo()))),
            pystray.MenuItem("Quit", lambda i, it: self.root.after(0, self.quit)),
        )
        self.tray = pystray.Icon("Daftar", img, "Daftar", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()
        return True

    def _notify(self, text):
        if self.tray is not None:
            try:
                self.tray.notify(text, "Daftar")
            except Exception:
                pass

    def on_close(self):
        if self.watcher and self.watcher.running and self._ensure_tray():
            self.root.withdraw()
            self._notify("Daftar is still sorting new downloads. Find it near the clock.")
            return
        self.quit()

    def quit(self):
        if self.watcher:
            self.watcher.stop()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()

    # ---------------------------------------------------------- dialogs

    def open_settings(self):
        SettingsDialog(self)

    def open_history(self):
        HistoryDialog(self)

    def about(self):
        messagebox.showinfo(APP_NAME, f"Daftar {__version__}\n\nReads, renames and sorts your files on "
                                      "this PC. Nothing is uploaded. Nothing is ever deleted.\n\n"
                                      f"OCR: {ocr.backend_name()}\nSettings: {S.app_dir()}")


class SettingsDialog:
    def __init__(self, app):
        self.app = app
        w = self.w = tk.Toplevel(app.root)
        w.title("Daftar settings")
        w.transient(app.root)
        w.resizable(False, False)
        cfg = app.cfg
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both")

        def section(text):
            ttk.Label(f, text=text, style="Why.TLabel").pack(anchor="w", pady=(10, 2))

        section("Renaming")
        self.rename = tk.StringVar(value=cfg["rename"])
        for val, label in (("all", "Rename every file Daftar understands"),
                           ("unclear", "Only rename unclear names like IMG_2031 or scan0001"),
                           ("none", "Never rename, only sort into folders")):
            ttk.Radiobutton(f, text=label, value=val, variable=self.rename).pack(anchor="w")
        section("Date in the name")
        self.datepos = tk.StringVar(value=cfg["date_position"])
        ttk.Radiobutton(f, text="At the start: 2026-03-14 Airtel Bill ₹706.pdf",
                        value="start", variable=self.datepos).pack(anchor="w")
        ttk.Radiobutton(f, text="At the end: Airtel Bill ₹706 2026-03-14.pdf",
                        value="end", variable=self.datepos).pack(anchor="w")
        section("Money")
        self.cur = tk.StringVar(value=cfg["currency_style"])
        ttk.Radiobutton(f, text="₹706", value="symbol", variable=self.cur).pack(anchor="w")
        ttk.Radiobutton(f, text="Rs 706", value="rs", variable=self.cur).pack(anchor="w")
        section("Local AI (optional)")
        self.ai = tk.BooleanVar(value=cfg["local_ai"])
        ttk.Checkbutton(f, text="Ask a local AI as a third reader, if one is running on this PC "
                                "(Ollama or Foundry Local)", variable=self.ai).pack(anchor="w")
        self.ai_url = tk.StringVar(value=cfg.get("local_ai_url") or "")
        r = ttk.Frame(f)
        r.pack(anchor="w", fill="x")
        ttk.Label(r, text="Address (blank = find it automatically):").pack(side="left")
        ttk.Entry(r, textvariable=self.ai_url, width=28).pack(side="left", padx=6)

        section("Windows")
        self.menu = tk.BooleanVar(value=winshell.context_menu_installed())
        self.startup = tk.BooleanVar(value=winshell.starts_with_windows())
        state = "normal" if winshell.is_windows() else "disabled"
        ttk.Checkbutton(f, text="Add ‘Sort with Daftar’ when you right-click a folder",
                        variable=self.menu, state=state).pack(anchor="w")
        ttk.Checkbutton(f, text="Start with Windows (quietly, near the clock) to auto-sort downloads",
                        variable=self.startup, state=state).pack(anchor="w")

        b = ttk.Frame(f)
        b.pack(fill="x", pady=(16, 0))
        ttk.Button(b, text="Save", style="Big.TButton", command=self.save).pack(side="right")
        ttk.Button(b, text="Cancel", command=w.destroy).pack(side="right", padx=6)
        w.grab_set()

    def save(self):
        c = self.app.cfg
        c.update(rename=self.rename.get(), date_position=self.datepos.get(),
                 currency_style=self.cur.get(), local_ai=self.ai.get(),
                 local_ai_url=self.ai_url.get().strip() or None)
        S.save(c)
        try:
            winshell.set_context_menu(self.menu.get())
            winshell.set_start_with_windows(self.startup.get())
        except Exception as e:
            messagebox.showwarning(APP_NAME, f"Some Windows settings could not be changed: {e}")
        self.app.planner = None       # use the new settings on the next scan
        self.w.destroy()


class HistoryDialog:
    def __init__(self, app):
        self.app = app
        w = self.w = tk.Toplevel(app.root)
        w.title("History and undo")
        w.geometry("820x420")
        w.transient(app.root)
        f = ttk.Frame(w, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Every sort Daftar has done. Select one and press Undo to put those files back.",
                  style="Sub.TLabel").pack(anchor="w", pady=(0, 6))
        cols = ("when", "what", "files", "state")
        self.tree = ttk.Treeview(f, columns=cols, show="headings")
        for c, label, wd in zip(cols, ("When", "What", "Files", "Status"), (160, 360, 70, 120)):
            self.tree.heading(c, text=label)
            self.tree.column(c, width=wd, anchor="w")
        self.tree.pack(fill="both", expand=True)
        b = ttk.Frame(f)
        b.pack(fill="x", pady=(8, 0))
        ttk.Button(b, text="Undo selected sort", command=self.undo).pack(side="right")
        ttk.Button(b, text="Close", command=w.destroy).pack(side="right", padx=6)
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for bt in history.batches()[:200]:
            when = datetime.fromtimestamp(bt["time"]).strftime("%d %b %Y, %H:%M")
            first = os.path.basename(bt["moves"][0]["to"]) if bt["moves"] else ""
            more = f" and {len(bt['moves']) - 1} more" if len(bt["moves"]) > 1 else ""
            self.tree.insert("", "end", iid=bt["id"], values=(
                when, f"{bt['label']}: {first}{more}", len(bt["moves"]),
                "Undone" if bt.get("undone") else "In place"))

    def undo(self):
        sel = self.tree.selection()
        if not sel:
            return
        n, problems = history.undo(sel[0])
        messagebox.showinfo(APP_NAME, f"Put back {n} file(s)." + ("\n\n" + "\n".join(problems[:10]) if problems else ""))
        self.refresh()


def run(start_folder=None, background=False):
    if sys.platform == "win32":
        try:   # crisp text on high-resolution screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        root.iconphoto(True, tk.PhotoImage(file=os.path.join(base, "assets", "daftar.png")))
    except Exception:
        pass
    App(root, start_folder=start_folder, background=background)
    root.mainloop()
