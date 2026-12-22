"""Read-only plan using the same naming and conversion functions as the writer."""
from i18n import tr
from collections import Counter
from pathlib import Path

from conversion import plan_audio
from inventory import infer_track
from planning import releases, layout
from sources import manual_alignment, apply_release


def preview_rows(items,settings,tags_for=None,*,overrides=None,selections=None,dest=None,cancel=None):
    tracks=[];rows=[];selections=selections or {}
    index = load_index(dest, settings) if dest else {}
    cue_images=set()
    from formats import parse_cue,resolve_cue_file
    for item in items:
        if cancel:cancel.check()
        if item.kind=="cue":
            try:
                source_root=item.source_root
                _,parts=parse_cue(item.path)
                cue_images.update(resolve_cue_file(item.path,p.file,source_root) for p in parts)
            except (ValueError,OSError):pass
    for item in items:
        if cancel:cancel.check()
        if item.kind not in ("audio","ncm","encrypted","iso","cue"):continue
        if item.kind in ("ncm","encrypted","iso","cue") or item.path in cue_images:
            if item.crypto:
                from platform_audio import STATUS
                rows.append(dict(source=str(item.library_rel),rule=tr('解密后匹配'),conversion=item.crypto.get("name","")+" · "+STATUS.get(item.crypto.get("state"),tr('待处理')),target="",note=item.crypto.get("detail","")));continue
            rows.append(dict(source=str(item.library_rel),rule=tr('展开后匹配'),conversion=tr('解密、提取或 CUE 分轨后确定'),target="",note=tr('此预览不会解密或展开原盘')));continue
        if not item.profile or item.error:
            rows.append(dict(source=str(item.library_rel),rule="",conversion=tr('无法规划'),target="",note=item.error));continue
        track=infer_track(item)
        if tags_for:track.tags=dict(tags_for(item))
        tracks.append(track)
    valid = []
    for track in tracks:
        try:
            plan_audio(track, settings)
            valid.append(track)
        except ValueError as exc:
            rows.append(dict(source=str(track.source.library_rel),rule="",conversion=tr('无法规划'),target="",note=str(exc),action="blocked"))
    for members in releases(valid, overrides):
        if cancel:cancel.check()
        choice = next((selections[t.edit_key]["metadata"] for t in members if selections.get(t.edit_key,{}).get("metadata")),None)
        if choice:
            apply_release(members, choice, manual_alignment(members, choice), manual=True)
            for track in members:
                track.tags.update((overrides or {}).get(track.edit_key,{}))
                track.tags.update(track.source.edits)
        try:
            planned = list(layout(members, settings))
        except ValueError as exc:
            for t in members:
                rows.append(dict(source=str(t.source.library_rel),rule="",conversion=tr('无法规划'),target="",note=str(exc),action="blocked"))
            continue
        for track,plan,rel in planned:
            note = tr('有损来源转 FLAC 不恢复音质') if plan.codec=="flac" and not track.profile.lossless else ""
            action = plan.mode
            if dest and (Path(dest)/rel).is_file():
                record = index.get(str(rel), {})
                action = "verify" if record.get("transform")==plan.signature else "existing"
            estimate = estimated_audio_bytes(track,plan)
            rows.append(dict(source=str(track.source.library_rel),rule=plan.rule or tr('默认设置'),conversion=plan.description,
                             estimated_bytes=estimate,album=track.tags.get("album",""),
                             target=str(rel),note=note,action=action,mode=plan.mode))
    for row in rows:
        row.setdefault("action","blocked" if row["conversion"]==tr('无法规划') else "pending")
    counts=Counter(r["target"].casefold() for r in rows if r["target"])
    for row in rows:
        if row["target"] and counts[row["target"].casefold()]>1:
            row["action"]="collision"
            row["note"]+=("；" if row["note"] else "")+tr('存在同名目标，写入时校验去重或添加后缀')
    return sorted(rows,key=lambda r:r["source"].casefold())


def load_index(dest, settings):
    import json
    from model import RECORDS, component
    root = Path(dest)
    if settings.output_profile != "library":
        root = root.parent / component(root.name + " - Records", 100)
    try:
        value = json.loads((root/RECORDS/"Index.json").read_text(encoding="utf-8"))
        return value if isinstance(value,dict) else {}
    except (ValueError, OSError):
        return {}


def action_label(action):
    return {"copy":tr('保留编码'),"remux":tr('重新封装'),"encode":tr('重新编码'),
            "verify":tr('待校验复用'),"existing":tr('已有目标待核对'),"pending":tr('待展开'),
            "blocked":tr('需处理'),"collision":tr('同名待核对')}.get(action,action)

def estimated_audio_bytes(track,plan):
    """Planning estimate only. Artwork, archives and unresolved containers are separate."""
    if plan.mode in ("copy","remux"):
        return track.source.size
    if plan.codec in ("flac","alac"):
        return round(track.profile.seconds*plan.rate*plan.channels*plan.bits/8*.65)
    if plan.codec == "aac":
        kbps=plan.signature["aac_kbps"]
    elif plan.signature.get("mp3_mode")=="cbr":
        kbps=plan.signature["quality"]
    else:
        kbps=(245,225,190,175,165,130,115,100,85,65)[plan.signature["quality"]]
    return round(track.profile.seconds*kbps*125)
