"""Paged library, review list and task history. Tree IDs refer to original rows."""
import csv
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from i18n import tr
from inventory import infer_track
from model import match_name, RECORDS
from ui import label, button, MUTED, FONT, TINT, INK, ACCENT


class Pager:
    size = 250

    def __init__(self, bar, view, values):
        self.view, self.values = view, values
        self.rows, self.page = [], 0
        self.caption = tk.StringVar()
        self.next = button(bar, '›', lambda:self.show(self.page+1), width=38)
        self.next.pack(side="right")
        label(bar, variable=self.caption, size=11, color=MUTED).pack(side="right",padx=8)
        self.prev = button(bar, '‹', lambda:self.show(self.page-1), width=38)
        self.prev.pack(side="right")
        self.show(0)

    def load(self, rows, keep=False):
        self.rows = rows
        self.show(self.page if keep else 0)

    def show(self, page):
        count = len(self.rows)
        self.page = min(max(0,page),max(0,(count-1)//self.size))
        start = self.page*self.size
        self.view.delete(*self.view.get_children())
        for i in range(start,min(start+self.size,count)):
            self.view.insert("", "end", iid=str(i), values=self.values(self.rows[i]), tags=("stripe",) if i%2 else ())
        self.caption.set(f"{start+1 if count else 0:,}–{min(start+self.size,count):,} / {count:,}")
        self.next.configure(state="normal" if start+self.size<count else "disabled")
        self.prev.configure(state="normal" if start else "disabled")
        self.view.yview_moveto(0)


def library_rows(app):
    app.search_rows = []
    groups = set()
    total = 0
    for index,item in enumerate(app.items):
        total += item.size
        if item.kind not in {"audio","ncm","encrypted","cue","iso"}:
            continue
        tags = app.effective_tags(item)
        track = infer_track(item)
        key = track.edit_key
        groups.add((tags.get("albumartist"),tags.get("album"),tags.get("date","")[:4],track.variant,tags.get("catalognumber")))
        corpus = str(item.library_rel)+" "+" ".join(tags.values())
        selected = app.selections.get(key,{}).get("cover") or app.cover_overrides.get(key)
        cover = tr("已选") if selected else tr("有") if item.has_cover else tr("待查")
        values = (tags.get("title",item.path.name),tags.get("artist",""),tags.get("album",""),
                  item.profile.codec.upper() if item.profile else item.crypto.get("name",item.kind.upper()),cover)
        flags=set()
        if not selected and not item.has_cover:flags.add(tr("未见内嵌封面"))
        if item.kind=="audio" and not all(item.tags.get(k) for k in ("artist","title","album")):flags.add(tr("缺少标签"))
        if item.kind in ("cue","iso") or item.path.suffix.lower() in (".dsf",".dff"):flags.add(tr("原盘与整轨"))
        if item.error:flags.add(tr("读取异常"))
        app.search_rows.append((index,corpus.casefold(),match_name(corpus),values,flags))
    app.summary_files.set(f"{len(app.search_rows):,}")
    app.summary_albums.set(f"{len(groups):,}")
    app.summary_size.set(f"{total/1024**3:.2f} GB" if total>=1024**3 else f"{total/1024**2:.1f} MB")
    filter_library(app)


def filter_library(app):
    query = app.filter.get().strip().casefold()
    folded = match_name(query)
    category = app.category.get()
    all_items = category == tr("音乐文件")
    rows = [r for r in app.search_rows if (all_items or category in r[4])
            and (not query or query in r[1] or (folded and folded in r[2]))]
    app.library_pager.load(rows)
    if app.search_rows:
        app.empty_state.place_forget()
    else:
        app.empty_state.place(relx=.5,rely=.5,anchor="center")
    app.inspector_title.set(tr("尚未选择音轨"))
    app.detail.set("")
    app.selection_sources.set(tr("选择一首歌，查看发行资料。"))
    app.art_label.configure(image=app.placeholder_photo)


def select_item(app, index):
    for pos, row in enumerate(app.library_pager.rows):
        if row[0] == index:
            if pos//Pager.size != app.library_pager.page:
                app.library_pager.show(pos//Pager.size)
            app.preview.selection_set(str(pos))
            app.preview.see(str(pos))
            app._selection()
            return


def scope_items(items, wanted):
    """Keep CUE descriptors and their images together, including failed retries."""
    from formats import parse_cue,resolve_cue_file
    paths = {i.path for i in items if str(i.library_rel) in wanted}
    for item in items:
        if item.kind != "cue":continue
        try:
            _,parts = parse_cue(item.path)
            links = {item.path} | {resolve_cue_file(item.path,p.file,item.source_root) for p in parts}
            if paths & links:paths.update(links)
        except (ValueError,OSError):
            continue
    return tuple(i for i in items if i.path in paths)


def result_values(row):
    labels = {"written":tr("已写入"), "unchanged":tr("无需改动"), "converted":tr("已转换"),
              "duplicate":tr("已合并"), "updated":tr("资料更新"), "moved":tr("已移动"), "error":tr("失败")}
    return (labels.get(row["status"],row["status"]),row.get("title") or row["source"],row.get("album",""),
            row.get("target",""),row.get("issues",""),row.get("metadata_source",""),row.get("cover_source",""))


def result_bar(app, parent):
    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x",padx=8,pady=(0,8))
    app.result_filter = tk.StringVar(value=tr("全部结果"))
    choices = [tr("全部结果"),tr("失败"),tr("有提示"),tr("缺少封面"),tr("已合并"),tr("无需改动")]
    ctk.CTkOptionMenu(bar,variable=app.result_filter,values=choices,command=lambda _:refresh_results(app),
                      width=134,height=34,fg_color=TINT,text_color=INK,button_color=ACCENT).pack(side="left")
    def retry():
        failed = {r["source"] for r in app.results if r["status"]=="error"}
        items = scope_items(app.items,failed)
        if not items:
            app.status.set(tr("当前扫描中没有可重试的失败文件。"))
            return
        from advanced_ui import show_plan
        show_plan(app,items,True)
    app.retry_button=button(bar,tr("重试失败项"),retry,width=110)
    app.retry_button.pack(side="left",padx=6)
    app.setting_widgets.append(app.retry_button)
    button(bar,tr("打开目标目录"),lambda:app._open(app.result_dest),width=116).pack(side="left")
    def history():
        from tkinter import filedialog
        folder = app.records_dir or Path(app.dest.get())/RECORDS
        path = filedialog.askopenfilename(parent=app,initialdir=str(folder),filetypes=[("Run","Run *.csv")])
        if not path:return
        try:
            path=Path(path)
            with path.open(encoding="utf-8-sig",newline="") as f:
                rows=list(csv.DictReader(f))
            if not rows or any(not {"source","target","status","issues"} <= r.keys() for r in rows):
                raise ValueError(tr("无法读取任务记录"))
            show_history(app,path.name,rows)
        except (ValueError,OSError,csv.Error) as exc:messagebox.showerror(tr("无法读取任务记录"),str(exc),parent=app)
    button(bar,tr("历史记录"),history,width=94).pack(side="left",padx=6)
    return bar


def show_history(app,name,rows):
    from ui import tree
    from dialogs import center
    dialog=ctk.CTkToplevel(app)
    dialog.title(name)
    dialog.geometry("980x610")
    dialog.transient(app)
    bar=ctk.CTkFrame(dialog,fg_color="transparent")
    bar.pack(fill="x",padx=18,pady=12)
    label(bar,name,size=13,bold=True).pack(side="left")
    view=tree(dialog,[("status",tr("状态"),100),("title",tr("曲名"),150),("album",tr("专辑"),150),
                      ("target",tr("目标路径"),310),("issues",tr("提示"),210),("metadata",tr("标签来源"),130),
                      ("artwork",tr("封面来源"),130)],app.scale)
    Pager(bar,view,result_values).load(rows)
    center(app,dialog)


def refresh_results(app):
    mode=app.result_filter.get()
    checks={tr("失败"):lambda r:r["status"]=="error",tr("有提示"):lambda r:bool(r.get("issues")),
            tr("缺少封面"):lambda r:r["status"]!="error" and not r.get("cover_source"),
            tr("已合并"):lambda r:r["status"]=="duplicate",tr("无需改动"):lambda r:r["status"]=="unchanged"}
    app.result_pager.load([r for r in app.results if checks[mode](r)] if mode in checks else app.results,keep=True)
