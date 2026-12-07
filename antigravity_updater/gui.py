"""Native GTK3 desktop GUI for Antigravity Software Updater on Pop!_OS."""

from __future__ import annotations

import datetime
import threading
from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import __version__
from .checker import ComponentStatus, check_all_updates
from .updater import (
    UpdateCancelledError,
    close_running_app,
    is_app_running,
    launch_antigravity_app,
    update_cli,
    update_desktop_app,
)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
ICON_PATH = ASSETS_DIR / "antigravity-updater.svg"

CSS = """
.banner-box {
    border-radius: 10px;
    padding: 14px 16px;
    background-color: alpha(@theme_selected_bg_color, 0.12);
    border: 1px solid alpha(@theme_selected_bg_color, 0.30);
}
.banner-box.up-to-date {
    background-color: alpha(#2e7d32, 0.14);
    border-color: alpha(#2e7d32, 0.35);
}
.banner-box.update-ready {
    background-color: alpha(#1a73e8, 0.16);
    border-color: alpha(#1a73e8, 0.42);
}
.banner-box.error-state {
    background-color: alpha(#d32f2f, 0.14);
    border-color: alpha(#d32f2f, 0.40);
}
.card {
    border-radius: 10px;
    padding: 14px 16px;
    background-color: alpha(@theme_base_color, 0.90);
    border: 1px solid alpha(@borders, 0.85);
}
.card-title {
    font-weight: 700;
    font-size: 14px;
}
.dim-label {
    opacity: 0.72;
    font-size: 12px;
}
.version-mono {
    font-family: monospace;
    font-size: 12px;
}
.pill {
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
.pill-ok {
    background-color: alpha(#2e7d32, 0.18);
    color: #4caf50;
}
.pill-update {
    background-color: alpha(#1a73e8, 0.20);
    color: #4285f4;
}
.pill-warn {
    background-color: alpha(#ed6c02, 0.20);
    color: #fb8c00;
}
.pill-err {
    background-color: alpha(#d32f2f, 0.20);
    color: #ef5350;
}
.notes-view, .log-view {
    font-size: 12px;
}
.log-view {
    font-family: monospace;
    font-size: 11px;
}
"""


class ComponentCard(Gtk.Box):
    """Card widget displaying status and actions for a single Antigravity component."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        on_update_clicked,
        on_launch_clicked=None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.get_style_context().add_class("card")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.pack_start(top_row, False, False, 0)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        top_row.pack_start(title_box, True, True, 0)

        self.title_label = Gtk.Label(label=title, xalign=0)
        self.title_label.get_style_context().add_class("card-title")
        title_box.pack_start(self.title_label, False, False, 0)

        self.path_label = Gtk.Label(label=subtitle, xalign=0)
        self.path_label.get_style_context().add_class("dim-label")
        self.path_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        title_box.pack_start(self.path_label, False, False, 0)

        self.pill = Gtk.Label(label="Checking...")
        self.pill.get_style_context().add_class("pill")
        self.pill.set_valign(Gtk.Align.START)
        top_row.pack_end(self.pill, False, False, 0)

        bottom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.pack_start(bottom_row, False, False, 0)

        self.version_label = Gtk.Label(label="Installed: —   •   Latest: —", xalign=0)
        self.version_label.get_style_context().add_class("version-mono")
        bottom_row.pack_start(self.version_label, True, True, 0)

        actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bottom_row.pack_end(actions_box, False, False, 0)

        self.launch_btn: Optional[Gtk.Button] = None
        if on_launch_clicked is not None:
            self.launch_btn = Gtk.Button(label="Launch")
            self.launch_btn.connect("clicked", lambda *_: on_launch_clicked())
            actions_box.pack_start(self.launch_btn, False, False, 0)

        self.update_btn = Gtk.Button(label="Update")
        self.update_btn.set_sensitive(False)
        self.update_btn.connect("clicked", lambda *_: on_update_clicked())
        actions_box.pack_start(self.update_btn, False, False, 0)

    def _set_pill(self, text: str, style_class: str) -> None:
        ctx = self.pill.get_style_context()
        for cls in ("pill-ok", "pill-update", "pill-warn", "pill-err"):
            ctx.remove_class(cls)
        ctx.add_class(style_class)
        self.pill.set_text(text)

    def set_checking(self) -> None:
        self._set_pill("Checking...", "pill-warn")
        self.update_btn.set_sensitive(False)
        self.update_btn.get_style_context().remove_class("suggested-action")

    def apply_status(self, status: ComponentStatus, busy: bool = False) -> None:
        self.path_label.set_text(status.install_path)
        inst = status.installed_version or "Not installed"
        latest = status.latest_version or "Unknown"
        date_suffix = f" ({status.release_date})" if status.release_date else ""
        self.version_label.set_text(f"Installed: {inst}   •   Latest: {latest}{date_suffix}")

        if self.launch_btn is not None:
            self.launch_btn.set_sensitive(status.is_installed and not busy)

        ctx = self.update_btn.get_style_context()
        ctx.remove_class("suggested-action")

        if status.error:
            self._set_pill("Check Failed", "pill-err")
            self.update_btn.set_label("Update")
            self.update_btn.set_sensitive(False)
            return

        if not status.is_installed:
            self._set_pill("Not Installed", "pill-warn")
            self.update_btn.set_label("Install")
            ctx.add_class("suggested-action")
            self.update_btn.set_sensitive(bool(status.download_url) and not busy)
        elif status.update_available:
            self._set_pill(f"Update {status.latest_version}", "pill-update")
            self.update_btn.set_label("Update Now")
            ctx.add_class("suggested-action")
            self.update_btn.set_sensitive(bool(status.download_url) and not busy)
        else:
            self._set_pill("Up to Date", "pill-ok")
            self.update_btn.set_label("Reinstall")
            self.update_btn.set_sensitive(bool(status.download_url) and not busy)


class UpdaterWindow(Gtk.ApplicationWindow):
    """Main window for the Antigravity Updater application."""

    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="Antigravity Updater")
        self.set_default_size(680, 620)
        self.set_border_width(0)

        if ICON_PATH.is_file():
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ICON_PATH), 64, 64, True)
                self.set_icon(pixbuf)
            except GLib.Error:
                pass

        self._app_status: Optional[ComponentStatus] = None
        self._cli_status: Optional[ComponentStatus] = None
        self._busy = False
        self._cancel_event: Optional[threading.Event] = None

        self._apply_css()
        self._build_ui()
        self.show_all()
        self.progress_box.hide()

        GLib.idle_add(self.start_check)

    def _apply_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _build_ui(self) -> None:
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("Antigravity Updater")
        header.set_subtitle(f"Pop!_OS Software Update Manager • v{__version__}")
        self.set_titlebar(header)

        self.check_btn = Gtk.Button(label="Check Now")
        self.check_btn.connect("clicked", lambda *_: self.start_check())
        header.pack_start(self.check_btn)

        self.spinner = Gtk.Spinner()
        header.pack_start(self.spinner)

        self.update_all_btn = Gtk.Button(label="Update All")
        self.update_all_btn.get_style_context().add_class("suggested-action")
        self.update_all_btn.set_sensitive(False)
        self.update_all_btn.connect("clicked", lambda *_: self.start_update_all())
        header.pack_end(self.update_all_btn)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(16)
        root.set_margin_bottom(16)
        root.set_margin_start(16)
        root.set_margin_end(16)
        self.add(root)

        # Summary Banner
        self.banner_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.banner_box.get_style_context().add_class("banner-box")
        root.pack_start(self.banner_box, False, False, 0)

        self.banner_title = Gtk.Label(label="Checking for Antigravity updates...", xalign=0)
        self.banner_title.get_style_context().add_class("card-title")
        self.banner_box.pack_start(self.banner_title, False, False, 0)

        self.banner_subtitle = Gtk.Label(
            label="Contacting antigravity.google to check the latest Linux releases.",
            xalign=0,
        )
        self.banner_subtitle.get_style_context().add_class("dim-label")
        self.banner_subtitle.set_line_wrap(True)
        self.banner_box.pack_start(self.banner_subtitle, False, False, 0)

        # Component Cards
        self.app_card = ComponentCard(
            title="Antigravity Desktop App",
            subtitle="/opt/antigravity",
            on_update_clicked=self.start_update_app,
            on_launch_clicked=self.on_launch_app,
        )
        root.pack_start(self.app_card, False, False, 0)

        self.cli_card = ComponentCard(
            title="Antigravity CLI (agy)",
            subtitle="~/.local/bin/agy",
            on_update_clicked=self.start_update_cli,
        )
        root.pack_start(self.cli_card, False, False, 0)

        # Relaunch option
        self.relaunch_check = Gtk.CheckButton(
            label="Automatically launch Antigravity Desktop App after updating"
        )
        self.relaunch_check.set_active(True)
        root.pack_start(self.relaunch_check, False, False, 0)

        # Progress Area (shown during updates)
        self.progress_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.progress_box.get_style_context().add_class("card")
        root.pack_start(self.progress_box, False, False, 0)

        prog_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.progress_box.pack_start(prog_top, False, False, 0)

        self.progress_label = Gtk.Label(label="Preparing update...", xalign=0)
        self.progress_label.set_ellipsize(Pango.EllipsizeMode.END)
        prog_top.pack_start(self.progress_label, True, True, 0)

        self.cancel_btn = Gtk.Button(label="Cancel")
        self.cancel_btn.connect("clicked", lambda *_: self.cancel_current_update())
        prog_top.pack_end(self.cancel_btn, False, False, 0)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_show_text(True)
        self.progress_box.pack_start(self.progress_bar, False, False, 0)

        # Release Notes
        notes_header = Gtk.Label(label="Latest Release Notes", xalign=0)
        notes_header.get_style_context().add_class("card-title")
        root.pack_start(notes_header, False, False, 0)

        notes_scroll = Gtk.ScrolledWindow()
        notes_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        notes_scroll.set_shadow_type(Gtk.ShadowType.IN)
        notes_scroll.set_min_content_height(140)
        root.pack_start(notes_scroll, True, True, 0)

        self.notes_view = Gtk.TextView()
        self.notes_view.set_editable(False)
        self.notes_view.set_cursor_visible(False)
        self.notes_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.notes_view.set_left_margin(10)
        self.notes_view.set_right_margin(10)
        self.notes_view.set_top_margin(8)
        self.notes_view.set_bottom_margin(8)
        self.notes_view.get_style_context().add_class("notes-view")
        notes_scroll.add(self.notes_view)

        # Collapsible Activity Log
        self.log_expander = Gtk.Expander(label="Activity Log")
        root.pack_start(self.log_expander, False, False, 0)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        log_scroll.set_shadow_type(Gtk.ShadowType.IN)
        log_scroll.set_min_content_height(100)
        self.log_expander.add(log_scroll)

        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_cursor_visible(False)
        self.log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log_view.set_left_margin(8)
        self.log_view.set_right_margin(8)
        self.log_view.set_top_margin(6)
        self.log_view.set_bottom_margin(6)
        self.log_view.get_style_context().add_class("log-view")
        log_scroll.add(self.log_view)

    def append_log(self, message: str) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {message}\n"

        def _append() -> bool:
            buf = self.log_view.get_buffer()
            end = buf.get_end_iter()
            buf.insert(end, line)
            mark = buf.create_mark(None, buf.get_end_iter(), False)
            self.log_view.scroll_to_mark(mark, 0.0, False, 0.0, 0.0)
            return False

        GLib.idle_add(_append)

    def _set_banner(self, title: str, subtitle: str, style_class: str = "") -> None:
        ctx = self.banner_box.get_style_context()
        for cls in ("up-to-date", "update-ready", "error-state"):
            ctx.remove_class(cls)
        if style_class:
            ctx.add_class(style_class)
        self.banner_title.set_text(title)
        self.banner_subtitle.set_text(subtitle)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.check_btn.set_sensitive(not busy)
        if busy:
            self.spinner.start()
        else:
            self.spinner.stop()
        if self._app_status:
            self.app_card.apply_status(self._app_status, busy=busy)
        if self._cli_status:
            self.cli_card.apply_status(self._cli_status, busy=busy)
        has_updates = bool(
            (self._app_status and self._app_status.update_available and self._app_status.download_url)
            or (self._cli_status and self._cli_status.update_available and self._cli_status.download_url)
        )
        self.update_all_btn.set_sensitive(has_updates and not busy)

    def start_check(self) -> bool:
        if self._busy:
            return False
        self._set_busy(True)
        self.app_card.set_checking()
        self.cli_card.set_checking()
        self._set_banner(
            "Checking for Antigravity updates...",
            "Fetching latest release metadata from antigravity.google...",
        )
        self.append_log("Checking installed and latest Antigravity versions...")

        def worker() -> None:
            app_st, cli_st = check_all_updates()
            GLib.idle_add(self._on_check_complete, app_st, cli_st)

        threading.Thread(target=worker, daemon=True).start()
        return False

    def _on_check_complete(
        self, app_st: ComponentStatus, cli_st: ComponentStatus
    ) -> bool:
        self._app_status = app_st
        self._cli_status = cli_st
        self._set_busy(False)

        self.append_log(
            f"Desktop App: installed={app_st.installed_version or 'none'}, latest={app_st.latest_version or 'unknown'}"
            + (f" (error: {app_st.error})" if app_st.error else "")
        )
        self.append_log(
            f"CLI (agy): installed={cli_st.installed_version or 'none'}, latest={cli_st.latest_version or 'unknown'}"
            + (f" (error: {cli_st.error})" if cli_st.error else "")
        )

        # Populate release notes
        notes_buf = self.notes_view.get_buffer()
        if app_st.release_notes:
            header = f"Antigravity App v{app_st.latest_version}"
            if app_st.release_date:
                header += f" — {app_st.release_date}"
            notes_buf.set_text(f"{header}\n\n{app_st.release_notes}")
        elif app_st.error and cli_st.error:
            notes_buf.set_text(
                f"Could not fetch release notes.\n\nDesktop App error: {app_st.error}\nCLI error: {cli_st.error}"
            )
        else:
            notes_buf.set_text("No release notes available for this release.")

        updates: list[str] = []
        if app_st.update_available:
            updates.append(f"Desktop App v{app_st.latest_version}")
        if cli_st.update_available:
            updates.append(f"CLI v{cli_st.latest_version}")

        if app_st.error and cli_st.error:
            self._set_banner(
                "Could not check for updates",
                f"Check your internet connection and try again. ({app_st.error})",
                "error-state",
            )
        elif updates:
            self._set_banner(
                "Antigravity update available!",
                "Ready to update: " + ", ".join(updates) + ".",
                "update-ready",
            )
        else:
            self._set_banner(
                "Antigravity is up to date",
                "Both Antigravity Desktop App and CLI match the latest official Linux releases.",
                "up-to-date",
            )
        return False

    def _confirm_close_running_app(self) -> bool:
        pids = is_app_running()
        if not pids:
            return True

        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text="Close running Antigravity to update?",
        )
        dialog.format_secondary_text(
            "Antigravity Desktop App is currently running. Closing it before replacing "
            "/opt/antigravity prevents file conflicts. Close it now and continue?"
        )
        response = dialog.run()
        dialog.destroy()
        if response != Gtk.ResponseType.YES:
            self.append_log("Update cancelled: user chose not to close running Antigravity.")
            return False

        close_running_app(log=self.append_log)
        return True

    def cancel_current_update(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            self.cancel_btn.set_sensitive(False)
            self.progress_label.set_text("Cancelling...")
            self.append_log("Cancellation requested by user.")

    def _update_progress(self, fraction: float, message: str) -> None:
        def _apply() -> bool:
            clamped = max(0.0, min(1.0, fraction))
            self.progress_bar.set_fraction(clamped)
            self.progress_bar.set_text(f"{int(clamped * 100)}%")
            self.progress_label.set_text(message)
            return False

        GLib.idle_add(_apply)

    def _run_update_tasks(self, update_app: bool, update_cli_flag: bool) -> None:
        if self._busy:
            return
        if update_app and not self._confirm_close_running_app():
            return

        self._cancel_event = threading.Event()
        self._set_busy(True)
        self.progress_box.show()
        self.cancel_btn.set_sensitive(True)
        self._update_progress(0.0, "Starting update...")
        self._set_banner("Installing update...", "Please wait while Antigravity is updated.")

        def worker() -> None:
            error_msg: Optional[str] = None
            cancelled = False
            did_update_app = False
            try:
                if update_cli_flag and self._cli_status:
                    self.append_log(f"Updating Antigravity CLI to v{self._cli_status.latest_version}...")
                    update_cli(
                        self._cli_status,
                        progress=self._update_progress,
                        cancel_event=self._cancel_event,
                        log=self.append_log,
                    )
                if update_app and self._app_status:
                    self.append_log(
                        f"Updating Antigravity Desktop App to v{self._app_status.latest_version}..."
                    )
                    update_desktop_app(
                        self._app_status,
                        progress=self._update_progress,
                        cancel_event=self._cancel_event,
                        log=self.append_log,
                    )
                    did_update_app = True
            except UpdateCancelledError as exc:
                cancelled = True
                error_msg = str(exc)
            except Exception as exc:  # noqa: BLE001
                error_msg = str(exc)

            GLib.idle_add(self._on_update_finished, did_update_app, cancelled, error_msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_finished(
        self, did_update_app: bool, cancelled: bool, error_msg: Optional[str]
    ) -> bool:
        self.progress_box.hide()
        self._cancel_event = None
        self._set_busy(False)

        if cancelled:
            self.append_log(f"Update cancelled: {error_msg}")
            self._set_banner("Update cancelled", error_msg or "Cancelled by user.", "error-state")
            return False

        if error_msg:
            self.append_log(f"ERROR: {error_msg}")
            self.log_expander.set_expanded(True)
            self._set_banner("Update failed", error_msg, "error-state")
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK,
                text="Antigravity Update Failed",
            )
            dialog.format_secondary_text(error_msg)
            dialog.run()
            dialog.destroy()
            return False

        if did_update_app and self.relaunch_check.get_active():
            try:
                launch_antigravity_app(log=self.append_log)
            except Exception as exc:  # noqa: BLE001
                self.append_log(f"Could not relaunch Antigravity: {exc}")

        self.start_check()
        return False

    def start_update_app(self) -> None:
        if self._app_status and self._app_status.download_url:
            self._run_update_tasks(update_app=True, update_cli_flag=False)

    def start_update_cli(self) -> None:
        if self._cli_status and self._cli_status.download_url:
            self._run_update_tasks(update_app=False, update_cli_flag=True)

    def start_update_all(self) -> None:
        do_app = bool(self._app_status and self._app_status.update_available and self._app_status.download_url)
        do_cli = bool(self._cli_status and self._cli_status.update_available and self._cli_status.download_url)
        if do_app or do_cli:
            self._run_update_tasks(update_app=do_app, update_cli_flag=do_cli)

    def on_launch_app(self) -> None:
        try:
            launch_antigravity_app(log=self.append_log)
        except Exception as exc:  # noqa: BLE001
            self.append_log(f"Launch failed: {exc}")
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK,
                text="Could not launch Antigravity",
            )
            dialog.format_secondary_text(str(exc))
            dialog.run()
            dialog.destroy()


class AntigravityUpdaterApp(Gtk.Application):
    """GTK Application wrapper."""

    def __init__(self) -> None:
        super().__init__(application_id="com.local.AntigravityUpdater")

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = UpdaterWindow(self)
        win.present()


def run_gui() -> int:
    """Launch the GTK3 GUI application."""
    app = AntigravityUpdaterApp()
    return app.run(None)
