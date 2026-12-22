"""Exercise the real GUI in an isolated state directory for packaged-build QA."""
import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def check_gui():
    previous=os.environ.get("LOCALAPPDATA")
    app=None
    with tempfile.TemporaryDirectory(prefix="MusicOrganizer-GuiCheck-") as temp:
        try:
            os.environ["LOCALAPPDATA"]=temp
            from gui import App
            from i18n import get_language,tr
            app=App();app.update()
            assert app.winfo_viewable(),"Main window is not viewable"
            assert app.winfo_width()>=600 and app.winfo_height()>=400,"Invalid window geometry"
            result=dict(language=get_language(),viewable=bool(app.winfo_viewable()),width=app.winfo_width(),height=app.winfo_height())
            from model import Settings
            assert app._settings_value()==Settings(),"First-run processing defaults changed"
            a=Path(temp)/"A";b=Path(temp)/"B"
            a.mkdir();b.mkdir();(a/"Nested").mkdir()
            a=a.resolve();b=b.resolve()
            from source_ui import SourceManager
            dialog=SourceManager(app);dialog.add_path(a);dialog.add_path(b);dialog.add_path(a);app.update()
            assert len(dialog.paths)==2
            try:dialog.add_path(a/"Nested")
            except ValueError:pass
            else:raise AssertionError("Nested roots accepted")
            dialog.listing.selection_set("1");dialog.move(-1)
            dialog.apply();app.update()
            assert app._source_paths()==[str(b),str(a)]
            assert app.scanned_source is None and app.run_button.cget("state")=="disabled"
            saved=__import__("json").loads(app.config_path.read_text(encoding="utf-8"))
            assert saved["extra_sources"]==[str(a)]
            app.show_page("settings");app.advanced.tabs.set(tr("音频精调"));app.update()
            # Exercise delayed visibility too, rather than just widget values.
            app.advanced.tabs.set(tr("外观"));app.advanced.tabs.set(tr("音频精调"))
            import tkinter as tk
            settled=tk.BooleanVar(value=False);app.after(160,lambda:settled.set(True));app.wait_variable(settled)
            assert app.advanced.tabs.tab(tr("音频精调")).winfo_ismapped(),"Audio tuning tab became hidden"
            fields=app.advanced_values;dsp=app.advanced.dsp_panel
            assert all(w.cget("state")=="disabled" for w in dsp.groups["soxr"])
            dsp.preset("33");app.update()
            assert app._settings_value().soxr_precision==33
            fields["soxr_precision"].set("20.5")
            try:app._settings_value()
            except ValueError:pass
            else:raise AssertionError("Fractional integer setting was truncated")
            fields["soxr_precision"].set(33)
            assert all(w.cget("state")=="disabled" for w in dsp.groups["swr"])
            fields["resample_cutoff_enabled"].set(True);fields["resample_cutoff"].set(98.25)
            fields["dsd_advanced"].set(True);fields["dsd_gain_db"].set(-2.5);app.update()
            assert all(w.cget("state")=="normal" for w in dsp.groups["dsd"])
            app._save()
            saved=__import__("json").loads(app.config_path.read_text(encoding="utf-8"))
            assert saved["advanced"]["resample_cutoff"]==98.25 and saved["advanced"]["dsd_gain_db"]==-2.5
            app.busy=True;app._state();app.update()
            assert app.sources_button.cget("state")=="disabled"
            assert all(w.cget("state")=="disabled" for widgets in dsp.groups.values() for w in widgets)
            app.busy=False;app._state();dsp.preset("default");app.update()
            assert app._settings_value()==Settings()
            result.update(multiple_source_controls=True,source_order=True,source_persistence=True,dsp_controls=True,
                          inactive_engine_disabled=True,fractional_controls_persist=True,busy_controls=True,defaults_preserved=True)
            app.show_page("settings");app.advanced.tabs.set(tr("苹果设备"));app.update()
            fields=app.advanced_values
            fields["output_profile"].set("ios");fields["apple_quality"].set("lossless")
            app.source.set(str(Path(temp)/"Disconnected source"));app.advanced.apple_panel.refresh()
            assert app.advanced.apple_panel.locations.get()
            app.source.set(str(b))
            fields["apple_archive_mode"].set("separate");fields["apple_archive_folder"].set(str(Path(temp)/"Originals"));app.update()
            assert app.advanced.apple_panel.path.cget("state")=="normal"
            assert app._settings_value().apple_quality=="lossless"
            fields["output_profile"].set("ipod");fields["ipod_model"].set("universal");app.update()
            assert fields["apple_quality"].get()=="standard"
            assert "lossless" not in app.advanced.apple_panel.quality.choices.values()
            fields["output_profile"].set("library");app.update()
            assert app.advanced.apple_panel.path.cget("state")=="disabled"
            for mode in ("dark","light"):
                app.appearance.set(mode);app.update()
                import customtkinter as ctk
                assert ctk.get_appearance_mode().lower()==mode
            for page in app.pages:
                app.show_page(page);app.update()
            result.update(device_controls=True,archive_controls=True,model_constraints=True,light_and_dark=True)
            from model import Item,Profile
            from inventory import infer_track
            from source_profiles import read_profile
            from workspace_ui import select_item
            rules=app.advanced.rules
            rules.add()
            assert rules.dirty and not app.custom_rules
            assert rules.preview_rules()[0]["actions"]["format"]=="mp3"
            assert not json.loads(app.config_path.read_text(encoding="utf-8"))["rules"]
            rules.reload()
            assert not rules.dirty and not app.custom_rules
            rules.add()
            rules.save_rule()
            assert len(app.custom_rules)==1 and not rules.dirty
            rules.remove()
            def make(root,n,namespace=""):
                name=Path("Mix")/f"{n:05}.flac"
                return Item(root/name,name,10,0,"audio",Profile("flac",44100,2,16,100),
                            {"album":"Test","artist":"Artist","title":f"Song {n}"},root=root,namespace=namespace)
            x,y=make(a,1),make(b,1)
            app.items=[x]
            lookup=app.lookup_panel
            lookup.set_context([x])
            lookup.tag_pick={"album":"Picked in A"}
            lookup.dirty=True
            app.source.set(str(a))
            assert not lookup.items and not lookup.dirty
            lookup.set_context([y])
            assert not lookup.tag_pick
            from dataclasses import replace
            x=make(a,1,"A")
            y=replace(make(b,1,"B"),edits={"title":"Manual B"})
            app.items=[x,y]
            lookup.set_context([x])
            lookup.tag_pick={"album":"Picked in A"}
            lookup.dirty=True
            lookup.apply()
            assert app.items[1].edits=={"title":"Manual B"}
            assert read_profile(b,Path(temp)/"MusicOrganizer"/"Profiles")["tracks"][str(y.rel)]["title"]=="Manual B"
            app.items=[make(a,n) for n in range(6001)]
            app._show_items()
            select_item(app,6000)
            assert app._selected()[0]==6000
            app.filter.set("Song 6000")
            assert len(app.library_pager.rows)==1
            select_item(app,6000)
            assert app._selected()[0]==6000
            app.filter.set("")
            app._invalidate_scan()
            result.update(draft_rules=True,physical_source_isolation=True,paged_selection=True)
            import wave
            import time
            def finish_task():
                deadline=time.monotonic()+30
                while app.busy and time.monotonic()<deadline:
                    app.update()
                    time.sleep(.01)
                app.update()
                assert not app.busy,app.status.get()
            with wave.open(str(a/"One.wav"),"wb") as f:
                f.setparams((2,2,44100,44100,"NONE","none"))
                f.writeframes(bytes(44100*4))
            (a/"Two.wav").write_bytes((a/"One.wav").read_bytes())
            app.extra_sources=[]
            app.source.set(str(a))
            app.dest.set("")
            app.online.set(False)
            app.show_page("library")
            app._scan()
            finish_task()
            assert len(app.items)==2,app.status.get()
            dest=Path(temp)/"Reviewed"
            app.dest.set(str(dest))
            app.filter.set("One")
            app.scope.set(tr("仅筛选结果"))
            app._review()
            finish_task()
            assert not dest.exists()
            dialog=app.grab_current()
            assert dialog and dialog is not app,app.status.get()
            from ui import ActionButton
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            launch=next(w for w in descendants(dialog) if isinstance(w,ActionButton) and w.cget("text")==tr("开始整理 · {0:,} 项").format(1))
            assert launch.winfo_ismapped()
            launch.invoke()
            finish_task()
            assert len(list(dest.rglob("*.flac")))==1 and app.results[0]["source"]=="One.wav",app.status.get()
            assert len(app.result_pager.rows)==1
            result["reviewed_scope_written"]=True
            captured=[];environments=[];original=subprocess.Popen
            def capture(command,**kwargs):
                captured.append(command);environments.append(kwargs.get("env",{}))
            try:
                subprocess.Popen=capture
                app.language.set("zh_CN" if get_language()=="en" else "en")
                app._restart_language();app=None
            finally:subprocess.Popen=original
            assert len(captured)==1 and Path(captured[0][0]).is_file(),captured
            assert captured[0][-2]=="--language"
            assert all(not key.startswith("NUITKA_ONEFILE_") and key!="NUITKA_ORIGINAL_ARGV0" for key in environments[0])
            if "__compiled__" in globals() or getattr(sys,"frozen",False):
                assert Path(captured[0][0]).suffix.lower()==".exe" and "pythonw" not in Path(captured[0][0]).name.lower(),captured
            if "__compiled__" in globals():assert Path(captured[0][0]).resolve()==Path(sys.argv[0]).resolve()
            result["restart_command_valid"]=True
            return result
        finally:
            if app is not None:app.destroy()
            if previous is None:os.environ.pop("LOCALAPPDATA",None)
            else:os.environ["LOCALAPPDATA"]=previous
