"""Desktop hierarchy and project selection alongside the sample preview."""

from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from inspect import signature
from queue import Empty, Queue
from threading import Event, Lock
import sqlite3
import tkinter as tk
from tkinter import font, ttk

from matplotlib.backend_bases import key_press_handler
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from .preview import depth_to_viz, open_polyscope_sample
from .selection import (
    Scope, is_hierarchy_selected, is_selected, read_rules,
    update_default_include, update_rule,
)
from .storage import StoragePreflightError
from .curation_catalog import _hierarchy_key


def _scope_selected(rules, scope, default_include):
    return is_hierarchy_selected(
        rules, scope.dataset, scope.release, scope.hierarchy, default_include
    ) if scope.release is not None else rules.get(Scope(scope.dataset), default_include)


def _single_monitor_geometry():
    """Return a Tk geometry string for the largest individual desktop monitor."""
    import json
    import subprocess

    query = """import json
import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk

display = Gdk.Display.get_default()
monitors = []
for index in range(display.get_n_monitors()):
    monitor = display.get_monitor(index)
    geometry = monitor.get_geometry()
    monitors.append((geometry.x, geometry.y, geometry.width, geometry.height, monitor.get_scale_factor()))
print(json.dumps(monitors))
"""
    try:
        result = subprocess.run(
            ["/usr/bin/python3", "-c", query],
            check=True, capture_output=True, text=True,
        )
        monitors = json.loads(result.stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
        return "1280x700"
    if not monitors:
        return "1280x700"
    x, y, width, height, scale = max(monitors, key=lambda item: item[2] * item[3])
    return f"{width * scale}x{height * scale}+{x * scale}+{y * scale}"


_GALLERY_PAGE_SIZE = 3


class _CurationWindow:
    def __init__(self, root, datasets, project, rules, default_include, protected_roots, open_sample):
        self.root = root
        self.project = project
        self.rules = rules
        self.default_include = default_include
        self.protected_roots = protected_roots
        self.open_sample = open_sample
        try:
            signature(open_sample).bind(None, None, Event())
            self.open_sample_accepts_cancel = True
        except (TypeError, ValueError):
            self.open_sample_accepts_cancel = False
        self.catalogs = datasets
        self.dataset_releases = {}
        self.scopes = {}
        self.samples = {}
        self.row_kind = {}
        self.row_cursor = {}
        self.loaded_rows = set()
        self.sample_rows = {}
        self.preview_row = None
        self.probe_callbacks = ()
        self.gallery_executor = ThreadPoolExecutor(max_workers=1)
        self.gallery_futures = []
        self.gallery_generation = 0
        self.gallery_cancel = Event()
        self.gallery_cache = OrderedDict()
        self.gallery_cache_bytes = 0
        self.gallery_cache_limit = 64 * 1024 * 1024
        self.gallery_cache_lock = Lock()
        self.gallery_axes = {}
        self.gallery_pending = set()
        self.catalog_availability = {
            dataset: catalog.available() for dataset, catalog in self.catalogs.items()
        }
        self.pending_after_ids = set()
        self.closed = False

        root.title(f"Curate all datasets — {project}")
        root.geometry(_single_monitor_geometry())
        root.minsize(800, 460)
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
            ui_font = font.nametofont(name, root=root)
            # Size by rendered height because Xft can scale the same font
            # request differently from Tk's reported display scaling.
            size = ui_font.cget("size")
            line_height = ui_font.metrics("linespace")
            ui_font.configure(size=round(size * 22 / line_height))
        body_font = font.nametofont("TkDefaultFont", root=root)
        tree_font = body_font.copy()
        tree_font.configure(size=round(tree_font.cget("size") * 1.65))
        heading_font = font.nametofont("TkHeadingFont", root=root).copy()
        heading_font.configure(size=round(heading_font.cget("size") * 1.2))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background="#171b22", foreground="#e8edf3")
        style.configure("TFrame", background="#171b22")
        style.configure("TLabel", background="#171b22", foreground="#e8edf3")
        style.configure(
            "TCheckbutton", background="#171b22", foreground="#f1f5f8",
            font=tree_font, padding=5, indicatorsize=max(32, tree_font.metrics("linespace")),
            indicatormargin=(2, 0, 10, 0),
        )
        style.map("TCheckbutton", background=[("active", "#171b22")], foreground=[("active", "#ffffff")])
        style.configure(
            "TButton", background="#283440", foreground="#f3f7fa",
            padding=(18, 13), font=font.nametofont("TkDefaultFont", root=root),
        )
        style.map("TButton", background=[("active", "#385160")], foreground=[("disabled", "#77818c")])
        style.configure("Include.TButton", background="#176a64", foreground="#f2fffd", padding=(18, 13))
        style.map("Include.TButton", background=[("active", "#21877d")])
        style.configure(
            "Treeview", background="#1b222b", fieldbackground="#1b222b",
            foreground="#f1f5f8", rowheight=tree_font.metrics("linespace") + 20,
            font=tree_font, indicatorsize=24, indicatormargins=(8, 6),
            borderwidth=0, relief="flat", lightcolor="#1b222b",
            darkcolor="#1b222b", focuscolor="#1b222b",
        )
        style.configure(
            "Treeview.Heading", background="#293541", foreground="#f0f5f8",
            padding=(10, 11), borderwidth=0, relief="flat",
            font=heading_font,
        )
        style.configure(
            "TScrollbar", background="#34414d", troughcolor="#1d242d",
            bordercolor="#171b22", arrowcolor="#aebdc9",
        )
        style.map("TScrollbar", background=[("active", "#4c6474")])
        style.configure("Horizontal.TScrollbar", background="#34414d", troughcolor="#1d242d")
        style.configure("Vertical.TScrollbar", background="#34414d", troughcolor="#1d242d")
        style.map("Treeview", background=[("selected", "#176a64")], foreground=[("selected", "#ffffff")])
        style.configure("Treeview", indicatorsize=34)
        panes = ttk.Panedwindow(root, orient="horizontal")
        self.panes = panes
        panes.pack(fill="both", expand=True)
        sidebar = ttk.Frame(panes, padding=8)
        viewer = ttk.Frame(panes, padding=8)
        panes.add(sidebar, weight=0)
        panes.add(viewer, weight=1)

        self.default_var = tk.BooleanVar(value=default_include)
        self.default_toggle = ttk.Checkbutton(
            sidebar, text="Include uncurated samples by default",
            variable=self.default_var, command=self._toggle_default_include,
        )
        self.default_toggle.pack(fill="x", padx=8, pady=(4, 12), anchor="w")
        listing = ttk.Frame(sidebar)
        listing.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(listing, columns=("include_rule", "included"), selectmode="browse")
        self.tree.heading("#0", text="Source hierarchy")
        self.tree.heading("include_rule", text="Include")
        self.tree.heading("included", text="Included")
        self.tree.column("#0", width=300, minwidth=170)
        rule_width = max(58, heading_font.measure("Include") + 16)
        count_width = heading_font.measure("Included") + 30
        self.tree.column("include_rule", width=rule_width, minwidth=rule_width, stretch=False, anchor="center")
        self.tree.column("included", width=count_width, stretch=False, anchor="center")
        scrollbar = ttk.Scrollbar(listing, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("pointer-hover", background="#293944")
        self.hover_row = None
        self.hover_after_id = None
        self.hover_popup = None
        self.tree.bind("<Button-1>", self._toggle_tree_rule, add="+")
        self.tree.bind("<Button-3>", self._clear_tree_rule, add="+")
        self.tree.bind("<Motion>", self._tree_hover)
        self.tree.bind("<Leave>", self._tree_leave)

        header = ttk.Frame(viewer)
        header.pack(fill="x")
        self.detail = ttk.Label(header, justify="left")
        self.detail.pack(side="left", fill="x", expand=True)
        self.open_3d_button = ttk.Button(
            header, text="Open 3D view", style="Include.TButton",
            command=self._open_selected_3d,
        )
        self.open_3d_button.pack(side="right", padx=(12, 0))
        self.open_3d_button.state(["disabled"])
        self.page_controls = ttk.Frame(header)
        self.previous_page = ttk.Button(self.page_controls, text="Previous", command=lambda: self._change_page(-1))
        self.page_label = ttk.Label(self.page_controls)
        self.next_page = ttk.Button(self.page_controls, text="Next", command=lambda: self._change_page(1))
        for widget in (self.previous_page, self.page_label, self.next_page):
            widget.pack(side="left", padx=3)
        self.preview_error = ttk.Label(viewer, justify="left")
        self.notice = ttk.Label(viewer, justify="left")
        self.notice.pack(side="bottom", fill="x")
        viewer.bind("<Configure>", self._wrap_labels)
        self.figure = Figure(layout="constrained", facecolor="#171b22")
        self.canvas = FigureCanvasTkAgg(self.figure, master=viewer)
        self.canvas.get_tk_widget().configure(background="#171b22", highlightthickness=0)
        self.toolbar = NavigationToolbar2Tk(self.canvas, viewer, pack_toolbar=False)
        self.toolbar.configure(background="#171b22")
        for child in self.toolbar.winfo_children():
            if isinstance(child, tk.Frame):
                child.configure(background="#171b22")
            elif isinstance(child, tk.Button):
                child.configure(background="#283440", activebackground="#385160", foreground="#e8edf3")
        self.toolbar.pack(side="bottom", fill="x")
        self.canvas.mpl_connect("key_press_event", key_press_handler)
        self.canvas.mpl_connect("button_press_event", self._open_gallery_sample)
        self.gallery_samples = []
        self.gallery_dataset = {}
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        dataset_rows = [self._populate(dataset, catalog) for dataset, catalog in sorted(datasets.items())]
        self._refresh_counts()
        self.tree.bind("<<TreeviewSelect>>", self._render_selection)
        self.tree.bind("<<TreeviewOpen>>", self._expand_row, add="+")
        first_row = dataset_rows[0]
        self.tree.selection_set(first_row)
        self.tree.focus(first_row)
        self.tree.focus_set()
        self._render_selection(None)
        root.bind("<Map>", self._set_initial_sash, add="+")
        self._schedule(300, self._set_initial_sash)
        self._schedule(100, self._poll_catalog_events)

    def _schedule(self, delay, callback, *args):
        holder = {}

        def invoke():
            after_id = holder["id"]
            self.pending_after_ids.discard(after_id)
            if not self.closed:
                callback(*args)

        holder["id"] = self.root.after(delay, invoke)
        self.pending_after_ids.add(holder["id"])
        return holder["id"]

    def _schedule_idle(self, callback, *args):
        holder = {}

        def invoke():
            after_id = holder["id"]
            self.pending_after_ids.discard(after_id)
            if not self.closed:
                callback(*args)

        holder["id"] = self.root.after_idle(invoke)
        self.pending_after_ids.add(holder["id"])
        return holder["id"]

    def close(self):
        """Stop background work and cancel callbacks before destroying Tk."""
        if self.closed:
            return
        self.closed = True
        for catalog in self.catalogs.values():
            catalog.close()
        self.gallery_cancel.set()
        for after_id in tuple(self.pending_after_ids):
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass
        self.pending_after_ids.clear()
        if self.hover_after_id is not None:
            self.hover_after_id = None
        idle_draw_id = getattr(self.canvas, "_idle_draw_id", None)
        if idle_draw_id is not None:
            try:
                self.canvas._tkcanvas.after_cancel(idle_draw_id)
            except tk.TclError:
                pass
            self.canvas._idle_draw_id = None
        for future in self.gallery_futures:
            future.cancel()
        self.gallery_executor.shutdown(wait=False, cancel_futures=True)

    def _set_initial_sash(self, _event=None):
        width = self.root.winfo_width()
        if width > 1000:
            self.panes.sashpos(0, int(width * 0.30))

    def _tree_hover(self, event):
        row = self.tree.identify_row(event.y)
        if row == self.hover_row:
            return
        self._clear_tree_hover()
        self.hover_row = row or None
        if not row:
            self.tree.configure(cursor="")
            return
        self.tree.configure(cursor="hand2" if row in self.samples else "")
        tags = list(self.tree.item(row, "tags"))
        self.tree.item(row, tags=(*tags, "pointer-hover"))
        self.hover_after_id = self._schedule(
            450, self._show_tree_tooltip, row, event.x_root, event.y_root
        )

    def _tree_leave(self, _event):
        self._clear_tree_hover()
        self.hover_row = None
        self.tree.configure(cursor="")

    def _clear_tree_hover(self):
        if self.hover_after_id is not None:
            try:
                self.root.after_cancel(self.hover_after_id)
            except tk.TclError:
                pass
            self.pending_after_ids.discard(self.hover_after_id)
            self.hover_after_id = None
        if self.hover_popup is not None:
            self.hover_popup.destroy()
            self.hover_popup = None
        if self.hover_row and self.tree.exists(self.hover_row):
            tags = tuple(tag for tag in self.tree.item(self.hover_row, "tags") if tag != "pointer-hover")
            self.tree.item(self.hover_row, tags=tags)

    def _show_tree_tooltip(self, row, x, y):
        self.hover_after_id = None
        if row != self.hover_row or not self.tree.exists(row):
            return
        sample = self.samples.get(row)
        scope = self.scopes.get(row)
        if sample:
            text = sample.source_id
        elif scope:
            text = " / ".join(part for part in (scope.dataset, scope.release, *scope.hierarchy) if part)
        else:
            return
        popup = tk.Toplevel(self.root)
        popup.wm_overrideredirect(True)
        popup.configure(background="#303b46")
        label = tk.Label(
            popup, text=text, justify="left", wraplength=700,
            background="#303b46", foreground="#edf3f7",
            padx=10, pady=7, font=font.nametofont("TkTextFont", root=self.root),
        )
        label.pack()
        popup.geometry(f"+{x + 14}+{y + 18}")
        self.hover_popup = popup

    def _wrap_labels(self, event):
        for label in (self.detail, self.preview_error, self.notice):
            label.configure(wraplength=max(1, event.width - 16))

    def _populate(self, dataset, catalog):
        releases, more = catalog.releases(limit=2)
        dataset_scope = Scope(dataset)
        if len(releases) == 1 and not more:
            release = releases[0][0]
            self.dataset_releases[dataset] = release
            dataset_scope = Scope(dataset, release)
        dataset_row = self.tree.insert("", "end", text=dataset, values=("☐", "…"), open=False)
        self.scopes[dataset_row] = dataset_scope
        self.row_kind[dataset_row] = "dataset"
        self._placeholder(dataset_row)
        return dataset_row

    def _placeholder(self, row):
        self.tree.insert(row, "end", text="", tags=("placeholder",))

    def _expand_row(self, event):
        row = self.tree.focus()
        if row not in self.loaded_rows and self.row_kind.get(row) in ("dataset", "scope"):
            self._load_children(row)

    def _load_children(self, row, *, after=None, merge=False):
        initial = after is None and not merge
        self.loaded_rows.add(row)
        if initial:
            for child in self.tree.get_children(row):
                if "placeholder" in self.tree.item(child, "tags"):
                    self.tree.delete(child)
        kind = self.row_kind.get(row)
        scope = self.scopes[row]
        catalog = self.catalogs[scope.dataset]
        if kind == "dataset":
            release = self.dataset_releases.get(scope.dataset)
            if release is None:
                entries, more = catalog.releases(after=after)
                for release_name, count, _direct in entries:
                    target_scope = Scope(scope.dataset, release_name)
                    child = next((candidate for candidate in self.tree.get_children(row)
                                  if self.scopes.get(candidate) == target_scope), None)
                    if child is None:
                        child = self.tree.insert(row, "end", text=f"{release_name} · {count:,}", values=("☐", "—"))
                        self.scopes[child] = target_scope
                        self.row_kind[child] = "scope"
                        self._placeholder(child)
                    else:
                        self.tree.item(child, text=f"{release_name} · {count:,}")
                if more:
                    self._more_row(row, "release", entries[-1][0])
                else:
                    self._clear_more_rows(row, "release")
                return
            scope = Scope(scope.dataset, release)
        if kind != "dataset" or scope.release is not None:
            parent_key = _hierarchy_key(scope.hierarchy) if scope.hierarchy else ""
            children, more_children = catalog.children(scope.release, parent_key, after=after)
            for label, _key, _hierarchy_json, count, _direct in children:
                hierarchy = (*scope.hierarchy, label)
                target_scope = Scope(scope.dataset, scope.release, hierarchy)
                child = next((candidate for candidate in self.tree.get_children(row)
                              if self.scopes.get(candidate) == target_scope), None)
                if child is None:
                    child = self.tree.insert(row, "end", text=f"{label} · {count:,}", values=("☐", "—"))
                    self.scopes[child] = target_scope
                    self.row_kind[child] = "scope"
                    self._placeholder(child)
                else:
                    self.tree.item(child, text=f"{label} · {count:,}")
            if initial or merge:
                samples, more_samples, cursor = catalog.samples(
                    scope.release, scope.hierarchy, limit=100, descendants=False,
                )
                self._insert_samples(row, samples)
            else:
                more_samples, cursor = False, None
            if more_children:
                self._more_row(row, "children", children[-1][0])
            else:
                self._clear_more_rows(row, "children")
            if more_samples:
                self._more_row(row, "samples", cursor)
            else:
                self._clear_more_rows(row, "samples")
            if (self.row_kind.get(row) == "scope" and scope.release is not None
                    and not scope.hierarchy):
                count = catalog.sample_count(scope.release)
                self.tree.item(row, text=f"{scope.release} · {count:,}")

    def _insert_samples(self, parent, samples):
        for sample in samples:
            existing = self.sample_rows.get(sample)
            if existing is not None and self.tree.exists(existing):
                continue
            label = sample.source_id.rstrip("/").rsplit("/", 1)[-1] or sample.source_id
            row = self.tree.insert(parent, "end", text=label, values=("☐", "—"))
            self.scopes[row] = Scope(self.scopes[parent].dataset, sample.release, source_id=sample.source_id)
            self.samples[row] = sample
            self.row_kind[row] = "sample"
            self.sample_rows[sample] = row

    def _more_row(self, parent, kind, cursor):
        self._clear_more_rows(parent, kind)
        row = self.tree.insert(parent, "end", text="Load more…", values=("", ""))
        self.row_kind[row] = f"more:{kind}"
        self.row_cursor[row] = cursor

    def _clear_more_rows(self, parent, kind):
        for row in self.tree.get_children(parent):
            if self.row_kind.get(row) == f"more:{kind}":
                self.tree.delete(row)
                self.row_kind.pop(row, None)
                self.row_cursor.pop(row, None)

    def _load_more(self, row):
        parent = self.tree.parent(row)
        kind = self.row_kind[row].split(":", 1)[1]
        cursor = self.row_cursor[row]
        self.tree.delete(row)
        if kind == "samples":
            scope = self.scopes[parent]
            release = scope.release or self.dataset_releases.get(scope.dataset)
            if release is None:
                return
            page, more, next_cursor = self.catalogs[scope.dataset].samples(
                release, scope.hierarchy, after=cursor[1], limit=100, descendants=False,
            )
            self._insert_samples(parent, page)
            if more:
                self._more_row(parent, "samples", next_cursor)
        else:
            self.loaded_rows.discard(parent)
            self._load_children(parent, after=cursor)

    def _delete_subtree(self, row):
        for child in self.tree.get_children(row):
            self._delete_subtree(child)
        sample = self.samples.pop(row, None)
        if sample is not None:
            self.sample_rows.pop(sample, None)
        self.scopes.pop(row, None)
        self.row_kind.pop(row, None)
        self.row_cursor.pop(row, None)
        self.loaded_rows.discard(row)
        if self.tree.exists(row):
            self.tree.delete(row)

    def _dataset_row(self, dataset):
        return next((row for row, scope in self.scopes.items()
                     if scope.dataset == dataset and self.row_kind.get(row) == "dataset"
                     and self.tree.exists(row)), None)

    def _reset_dataset_tree(self, dataset):
        row = self._dataset_row(dataset)
        if row is None:
            return []
        for child in self.tree.get_children(row):
            self._delete_subtree(child)
        self.loaded_rows.discard(row)
        releases, more = self.catalogs[dataset].releases(limit=2)
        self.dataset_releases.pop(dataset, None)
        if len(releases) == 1 and not more:
            release = releases[0][0]
            self.dataset_releases[dataset] = release
            self.scopes[row] = Scope(dataset, release)
        else:
            self.scopes[row] = Scope(dataset)
        self._load_children(row)
        affected = [current for current, scope in self.scopes.items()
                    if scope.dataset == dataset and self.tree.exists(current)]
        self._refresh_counts(affected)
        return affected

    def _refresh_dataset_tree(self, dataset):
        releases, more = self.catalogs[dataset].releases(limit=2)
        current_release = releases[0][0] if len(releases) == 1 and not more else None
        if self.dataset_releases.get(dataset) != current_release:
            return self._reset_dataset_tree(dataset)
        if current_release is None:
            self.dataset_releases.pop(dataset, None)
        rows = [row for row, scope in self.scopes.items()
                if scope.dataset == dataset and self.row_kind.get(row) in ("dataset", "scope")
                and self.tree.exists(row) and self.tree.item(row, "open")]

        def depth(row):
            result = 0
            while row:
                result += 1
                row = self.tree.parent(row)
            return result

        rows.sort(key=depth)
        for row in rows:
            self._load_children(row, merge=True)
        affected = [current for current, scope in self.scopes.items()
                    if scope.dataset == dataset and self.tree.exists(current)]
        self._refresh_counts(affected)
        return affected

    def _poll_catalog_events(self):
        for dataset, catalog in self.catalogs.items():
            try:
                changed = catalog.changed()
                available = catalog.available()
            except (OSError, sqlite3.Error, ValueError) as exc:
                self.notice.configure(text=f"{dataset}: sample catalog unavailable: {exc}")
                continue
            if not changed:
                continue
            previous = self.catalog_availability.get(dataset, False)
            self.catalog_availability[dataset] = available
            if previous != available:
                self._reset_dataset_tree(dataset)
            elif available:
                self._refresh_dataset_tree(dataset)
        if not self.closed:
            self._schedule(100, self._poll_catalog_events)

    def _refresh_counts(self, rows=None):
        if rows is None:
            for row in tuple(self.row_kind):
                if not self.tree.exists(row):
                    self.row_kind.pop(row, None)
                    self.row_cursor.pop(row, None)
                    self.loaded_rows.discard(row)
            scopes = tuple(self.scopes.items())
        else:
            scopes = ((row, self.scopes[row]) for row in rows if row in self.scopes)
        for row, scope in scopes:
            if not self.tree.exists(row):
                continue
            selected = is_selected(
                self.rules, scope.dataset, self.samples[row].release, self.samples[row].hierarchy,
                self.samples[row].source_id, self.default_include,
            ) if row in self.samples else _scope_selected(
                self.rules, scope, self.default_include
            )
            self.tree.set(row, "include_rule", "☑" if selected else "☐")
            if row in self.samples:
                self.tree.set(row, "included", "Yes" if selected else "No")
            elif self.row_kind.get(row) in ("dataset", "scope"):
                catalog = self.catalogs[scope.dataset]
                is_dataset_root = self.row_kind.get(row) == "dataset"
                total = (catalog.total_count() if is_dataset_root or scope.release is None
                         else catalog.sample_count(scope.release, scope.hierarchy))
                included = catalog.included_count(
                    self.rules, self.default_include, scope.release, scope.hierarchy
                )
                self.tree.set(row, "included", f"{included:,}/{total:,}")

    def _current_row(self):
        selected = self.tree.selection()
        return selected[0] if selected else None

    def _render_selection(self, _event):
        row = self._current_row()
        if row == self.preview_row:
            return
        self.preview_row = row
        selected_scope = self.scopes.get(row)
        self.notice.configure(text="")
        self.preview_error.pack_forget()
        if row in self.row_kind and self.row_kind[row].startswith("more:"):
            self._load_more(row)
            return
        for callback in self.probe_callbacks:
            self.canvas.mpl_disconnect(callback)
        self.probe_callbacks = ()
        self.page_start = 0
        sample = self.samples.get(row)
        if sample is not None:
            self.open_3d_button.state(["disabled"])
            self.gallery_single_sample = True
            self.gallery_samples = [sample]
            self.gallery_cursor = None
            self.gallery_has_more = False
            self.gallery_cursor_stack = [None]
            self.gallery_dataset[sample] = self.scopes[row].dataset
            self.detail.configure(text=f"{sample.source_id}\n2D sample views")
            self._queue_scene_gallery()
            self.canvas.draw_idle()
            return
        self.open_3d_button.state(["disabled"])
        self.gallery_single_sample = False

        scope = self.scopes.get(row)
        release = (scope.release or self.dataset_releases.get(scope.dataset)) if scope else None
        caption = " / ".join(part for part in ((scope.dataset, *scope.hierarchy) if scope else ()) if part)
        self.gallery_cursor = None
        self.gallery_has_more = False
        self.gallery_cursor_stack = [None]
        self.gallery_release = release
        if scope and release is not None:
            self.gallery_samples, more, cursor = self.catalogs[scope.dataset].samples(
                release, scope.hierarchy, limit=_GALLERY_PAGE_SIZE,
            )
            self.gallery_cursor = cursor if more else None
            self.gallery_has_more = more
        else:
            self.gallery_samples = []
        self.gallery_dataset.update({candidate: scope.dataset for candidate in self.gallery_samples})
        self.detail.configure(text=f"{caption}\nScene samples · select a row to inspect its 2D views.")
        self._queue_scene_gallery()
        self.canvas.draw_idle()

    def _change_page(self, direction):
        row = self._current_row()
        scope = self.scopes.get(row)
        release = (scope.release or self.dataset_releases.get(scope.dataset)) if scope else None
        if not scope or release is None:
            return
        if direction < 0:
            if len(self.gallery_cursor_stack) < 2:
                return
            self.gallery_cursor_stack.pop()
            after = self.gallery_cursor_stack[-1]
        else:
            if not self.gallery_has_more or self.gallery_cursor is None:
                return
            after = self.gallery_cursor
            self.gallery_cursor_stack.append(after)
        page, more, cursor = self.catalogs[scope.dataset].samples(
            release, scope.hierarchy, after=after,
            limit=_GALLERY_PAGE_SIZE,
        )
        self.gallery_samples = page
        self.gallery_cursor = cursor if more else None
        self.gallery_has_more = more
        self.gallery_dataset.update({candidate: scope.dataset for candidate in page})
        self.page_start = 0
        self._queue_scene_gallery()
        self.canvas.draw_idle()

    def _queue_scene_gallery(self):
        """Immediately show the current selection and cancel stale preview work."""
        self.gallery_cancel.set()
        for future in self.gallery_futures:
            future.cancel()
        self.gallery_futures.clear()
        self.gallery_generation += 1
        generation = self.gallery_generation
        self.gallery_cancel = Event()
        self.gallery_pending.clear()
        self._draw_scene_gallery(generation)

    def _draw_scene_gallery(self, generation):
        if generation != self.gallery_generation:
            return
        self.figure.clear()
        self.toolbar.update()
        self.preview_error.pack_forget()
        self.preview_error.configure(text="")
        self.gallery_futures.clear()
        self.gallery_results = Queue()
        total = len(self.gallery_samples)
        visible = self.gallery_samples[self.page_start:self.page_start + _GALLERY_PAGE_SIZE]
        if self.gallery_has_more or len(self.gallery_cursor_stack) > 1:
            self.page_controls.pack(side="right")
            page_number = len(self.gallery_cursor_stack)
            self.page_label.configure(text=f"Page {page_number}")
            self.previous_page.state(["disabled" if page_number == 1 else "!disabled"])
            self.next_page.state(["!disabled" if self.gallery_has_more else "disabled"])
        else:
            self.page_controls.pack_forget()

        self.gallery_axes.clear()
        rows = max(1, len(visible))
        if self.gallery_single_sample:
            grid = self.figure.add_gridspec(
                3, 2, height_ratios=(1.0, 1.0, 0.8), hspace=0.12, wspace=0.16,
            )
            positions = ((0, 0), (0, 1), (1, 0), (1, 1))
            axes = (
                *(self.figure.add_subplot(grid[row, column]) for row, column in positions),
                self.figure.add_subplot(grid[2, :]),
            )
            gallery_layout = [(self.gallery_samples[0], axes)] if self.gallery_samples else []
        else:
            grid = self.figure.add_gridspec(
                rows, 5, height_ratios=[1] * rows,
                width_ratios=(1.1, 1.1, 1.1, 1.1, 1.0), hspace=0.18, wspace=0.16,
            )
            gallery_layout = [
                (sample, tuple(self.figure.add_subplot(grid[index, column]) for column in range(5)))
                for index, sample in enumerate(visible)
            ]
        for index, (sample, axes) in enumerate(gallery_layout):
            for axis in axes:
                axis._mdda_sample = sample
                axis.set_facecolor("#202833")
                axis.title.set_color("#ffffff")
                axis.set_axis_off()
            axes[0].set_title("Loading sample…", color="#ffffff", fontsize=10, fontweight="semibold")
            axes[1].set_title("Depth / target", color="#ffffff", fontsize=10, fontweight="semibold")
            axes[2].set_title("RGB + target overlay", color="#ffffff", fontsize=10, fontweight="semibold")
            axes[3].set_title("Ray Z", color="#ffffff", fontsize=10, fontweight="semibold")
            axes[4].set_title("Depth / target distribution", color="#ffffff", fontsize=10, fontweight="semibold")
            axes[4].set_axis_on()
            axes[4].tick_params(colors="#aebdc9", labelsize=8)
            for spine in axes[4].spines.values():
                spine.set_color("#465360")
            self.gallery_axes[sample] = axes
            self.gallery_pending.add(sample)
            self.gallery_futures.append(self.gallery_executor.submit(
                self._load_gallery_sample, self.gallery_results, generation, index, sample,
                self.gallery_cancel,
            ))
        if self.gallery_samples:
            self.root = self.tree.winfo_toplevel()
            self._schedule(30, self._show_gallery_results, generation)

    def _load_gallery_sample(self, results, generation, index, sample, cancel_event):
        if cancel_event.is_set():
            return
        with self.gallery_cache_lock:
            cached = self.gallery_cache.get(sample)
            if cached is not None:
                self.gallery_cache.move_to_end(sample)
        if cached is not None:
            if not cancel_event.is_set():
                results.put((generation, index, sample, cached, None))
            return
        try:
            if self.open_sample_accepts_cancel:
                result = self.open_sample(
                    self.gallery_dataset[sample], sample, cancel_event
                )
            else:
                result = self.open_sample(self.gallery_dataset[sample], sample)
            error = None
        except (OSError, RuntimeError, ValueError) as exc:
            result = None
            error = str(exc)
        if cancel_event.is_set():
            return
        results.put((generation, index, sample, result, error))

    def _cache_gallery_sample(self, sample, arrays):
        size = sum(value.nbytes for value in arrays.values())
        if size > self.gallery_cache_limit:
            return
        with self.gallery_cache_lock:
            previous = self.gallery_cache.pop(sample, None)
            if previous is not None:
                self.gallery_cache_bytes -= sum(value.nbytes for value in previous.values())
            self.gallery_cache[sample] = arrays
            self.gallery_cache_bytes += size
            while self.gallery_cache_bytes > self.gallery_cache_limit and self.gallery_cache:
                _old_sample, old_arrays = self.gallery_cache.popitem(last=False)
                self.gallery_cache_bytes -= sum(value.nbytes for value in old_arrays.values())

    def _show_gallery_results(self, generation):
        import numpy as np

        if generation != self.gallery_generation:
            return
        changed = False
        while True:
            try:
                result_generation, index, sample, arrays, error = self.gallery_results.get_nowait()
            except Empty:
                break
            if result_generation != generation:
                continue
            axes = self.gallery_axes.get(sample)
            self.gallery_pending.discard(sample)
            if axes is None:
                continue
            if error is None:
                self._cache_gallery_sample(sample, arrays)
            rgb_axis, depth_axis, interpolated_depth_axis, ray_z_axis, histogram_axis = axes
            if error:
                rgb_axis.set_title("Preview unavailable", color="#ff9a9a", fontsize=9)
                self.preview_error.configure(text=f"Cannot preview {sample.source_id}: {error}")
                self.preview_error.pack(fill="x", after=self.detail.master)
                changed = True
                continue
            rgb_axis.imshow(arrays["rgb"], interpolation="nearest")
            rgb_axis.set_title(sample.source_id.rsplit("/", 1)[-1], color="#ffffff", fontsize=10, fontweight="semibold")
            has_disparity = "disparity_px" in arrays
            has_metric_geometry = bool(arrays["geometry_valid"].any())
            z_depth = (arrays["range_m"] * arrays["rays"][..., 2]
                       if has_metric_geometry else arrays.get("disparity_px", arrays["range_m"]))
            valid = arrays["geometry_valid"] if has_metric_geometry else np.isfinite(z_depth)
            if self.gallery_single_sample:
                if valid.any() and has_metric_geometry:
                    self.open_3d_button.state(["!disabled"])
                elif has_disparity and not has_metric_geometry:
                    self.open_3d_button.state(["disabled"])
                    self.detail.configure(text=f"{sample.source_id}\nDisparity targets; metric geometry unavailable")
                else:
                    self.detail.configure(text=f"{sample.source_id}\nNo valid geometry for 3D")
            if has_disparity and not has_metric_geometry:
                depth_axis.set_title("Stereo disparity (Q pixels)", color="#ffffff", fontsize=9)
                if self.gallery_single_sample:
                    self.detail.configure(text=f"{sample.source_id}\nDisparity targets; metric geometry unavailable")
            z_depth_viz = depth_to_viz(-z_depth if has_disparity and not has_metric_geometry else z_depth, valid)
            depth_axis.imshow(z_depth_viz, interpolation="nearest")
            rgb_uint8 = np.rint(np.clip(arrays["rgb"], 0, 1) * 255).astype(np.uint8)
            overlay = ((rgb_uint8.astype(np.float32) + z_depth_viz) * 0.5).astype(np.uint8)
            interpolated_depth_axis.imshow(overlay, interpolation="nearest")
            interpolated_depth_axis.set_title(
                "RGB + disparity overlay" if has_disparity and not has_metric_geometry
                else "RGB + Z-depth overlay",
                color="#ffffff", fontsize=10, fontweight="semibold",
            )
            ray_z = arrays["rays"][..., 2]
            ray_min, ray_max = np.percentile(ray_z, (1, 99))
            if ray_max - ray_min < 1e-6:
                ray_min, ray_max = float(ray_z.min()), float(ray_z.max())
                if ray_max - ray_min < 1e-6:
                    ray_min, ray_max = ray_min - 0.01, ray_max + 0.01
            ray_z_axis.imshow(
                ray_z, cmap="Spectral", vmin=ray_min, vmax=ray_max,
                interpolation="nearest",
            )
            ray_z_axis.set_title(
                ("Uncalibrated display rays" if has_disparity and not has_metric_geometry
                 else f"Ray Z · {ray_min:.2f} to {ray_max:.2f}"),
                color="#ffffff", fontsize=10, fontweight="semibold",
            )
            valid_depth = z_depth[valid]
            if valid_depth.size:
                histogram_axis.hist(valid_depth, bins=48, color="#57c7b5", alpha=0.9)
            metric_label = has_metric_geometry
            histogram_axis.set_title("Z-depth distribution" if metric_label else "Disparity distribution", color="#ffffff", fontsize=10, fontweight="semibold")
            histogram_axis.set_xlabel("Meters" if metric_label else "Quarter-resolution pixels", color="#aebdc9", fontsize=8)
            histogram_axis.set_ylabel("Pixels", color="#aebdc9", fontsize=8)
            histogram_axis.grid(axis="y", color="#35414d", alpha=0.7)
            changed = True
        if changed:
            self.canvas.draw_idle()
        if self.gallery_pending:
            self._schedule(50, self._show_gallery_results, generation)

    def _open_gallery_sample(self, event):
        if event.button != 1 or event.inaxes is None:
            return
        sample = getattr(event.inaxes, "_mdda_sample", None)
        row = self.sample_rows.get(sample)
        if row is None:
            parent = self._current_row()
            scope = self.scopes.get(parent)
            if (
                sample is not None and scope is not None
                and (scope.release or self.dataset_releases.get(scope.dataset)) == sample.release
                and sample.hierarchy[:len(scope.hierarchy)] == scope.hierarchy
            ):
                if parent not in self.loaded_rows:
                    self._load_children(parent)
                row = self.tree.insert(parent, "end", text=sample.source_id, values=("☐", "—"))
                self.scopes[row] = Scope(scope.dataset, sample.release, source_id=sample.source_id)
                self.samples[row] = sample
                self.row_kind[row] = "sample"
                self.sample_rows[sample] = row
        if row:
            self.tree.selection_set(row)
            self.tree.focus(row)
            self.tree.see(row)

    def _open_selected_3d(self):
        row = self._current_row()
        sample = self.samples.get(row)
        if sample is None:
            return
        try:
            open_polyscope_sample(sample.path)
        except (OSError, RuntimeError) as exc:
            self.preview_error.configure(text=str(exc))
            self.preview_error.pack(fill="x", after=self.detail.master)

    def _toggle_tree_rule(self, event):
        row = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        if not row or column != "#1":
            return
        if row not in self.scopes:
            return "break"
        self.tree.selection_set(row)
        self.tree.focus(row)
        scope = self.scopes[row]
        sample = self.samples.get(row)
        effective = is_selected(
            self.rules, scope.dataset, sample.release, sample.hierarchy,
            sample.source_id, self.default_include,
        ) if sample else _scope_selected(self.rules, scope, self.default_include)
        value = not effective
        try:
            update_rule(self.project, scope, value, protected_roots=self.protected_roots)
            self.rules = read_rules(self.project)
        except (OSError, ValueError, StoragePreflightError) as exc:
            self.notice.configure(text=f"Could not save project\n{exc}")
            return "break"
        self._refresh_counts()
        self.notice.configure(text=f"Saved project {self.project.name}")
        return "break"

    def _clear_tree_rule(self, event):
        row = self.tree.identify_row(event.y)
        if not row or self.tree.identify_column(event.x) != "#1":
            return
        if row not in self.scopes:
            return "break"
        try:
            update_rule(self.project, self.scopes[row], None, protected_roots=self.protected_roots)
            self.rules = read_rules(self.project)
        except (OSError, ValueError, StoragePreflightError) as exc:
            self.notice.configure(text=f"Could not save project\n{exc}")
            return "break"
        self._refresh_counts()
        self.notice.configure(text="Cleared row rule; inherited inclusion policy")
        return "break"

    def _toggle_default_include(self):
        value = bool(self.default_var.get())
        try:
            update_default_include(self.project, value, protected_roots=self.protected_roots)
            self.default_include = value
            self._refresh_counts()
        except (OSError, ValueError, StoragePreflightError) as exc:
            self.default_var.set(self.default_include)
            self.notice.configure(text=f"Could not save project\n{exc}")
            return
        policy = "include" if value else "exclude"
        self.notice.configure(text=f"Uncurated samples will {policy} by default")


def show_curation(datasets, project, rules, default_include, protected_roots, *, open_sample):
    """Run a desktop session over all published datasets and one project."""
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise ValueError(f"Graphical curation needs a desktop display ({exc})") from exc
    try:
        window = _CurationWindow(root, datasets, project, rules, default_include, protected_roots, open_sample)
        root.protocol("WM_DELETE_WINDOW", root.quit)
        root.mainloop()
    finally:
        if "window" in locals():
            window.close()
        root.destroy()
