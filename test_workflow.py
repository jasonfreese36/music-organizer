"""Regression cases from the 1.5 product review, with isolated generated files."""
import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
from unittest.mock import patch

from engine import Organizer
from inventory import scan, infer_track
from media import Tools, patch_tags, read_audio
from model import Settings, Cancel
from preview import preview_rows
from source_profiles import save_profiles, load_profiles, profile_path


def run(root):
    root.mkdir(parents=True)
    os.environ["LOCALAPPDATA"]=str(root/"State")
    a,b=root/"A",root/"B"
    a.mkdir()
    b.mkdir()
    tools,cancel=Tools(),Cancel()
    settings=Settings(online=False)
    def generate(path,rate,year,freq):
        tools.ff(["-y","-f","lavfi","-i",f"sine=frequency={freq}:sample_rate={rate}:duration=1",
                  "-ac","2","-c:a","flac","-sample_fmt","s32","-bits_per_raw_sample","24",path],cancel)
        patch_tags(path,dict(title="Song",artist="Artist",albumartist="Artist",album="Greatest Hits",
                             date=year,tracknumber="1",label="A"),None)
    generate(a/"01.flac",44100,"1999",440)
    generate(a/"02.flac",44100,"2010",660)
    generate(a/"03.flac",96000,"2018",880)
    shutil.copyfile(a/"01.flac",b/"01.flac")
    patch_tags(b/"01.flac",dict(label="B"),None)
    cache=root/"cache.sqlite"
    items,_=scan([a,b],tools,cancel,cache_path=cache)
    with patch("inventory.read_audio",side_effect=AssertionError("Unchanged file probed")):
        again,_=scan([a,b],tools,cancel,cache_path=cache)
        assert again==items
    patch_tags(b/"01.flac",dict(genre="Jazz"),None)
    with patch("inventory.read_audio",wraps=read_audio) as probe:
        items,_=scan([a,b],tools,cancel,cache_path=cache)
        assert probe.call_count==1 and items[-1].tags["genre"]=="Jazz"
    original={i.path:hashlib.sha256(i.path.read_bytes()).digest() for i in items}
    def organize(subset,dest,options=settings,**kw):
        job=Organizer([a,b],root/dest,subset,options,tools,cancel,cache_folder=root/"Cache",**kw)
        return job.run(),job
    rows=preview_rows(items[:3],settings)
    assert len(set(r["target"] for r in rows))==3
    report,job=organize(items[:3],"Years")
    assert {r["target"] for r in rows}=={r["target"] for r in job.rows}
    dates=[infer_track(i).edit_key for i in items]
    assert len(set(dates))==4
    other=replace(items[0],tags=items[0].tags|{"albumartist":"Other"})
    assert infer_track(other).edit_key!=dates[0]
    pair=[items[0],items[-1]]
    report,job=organize(pair,"Duplicates")
    assert (report["unique_outputs"], report["duplicates"],report["errors"])==(1,1,0),report
    path=next((root/"Duplicates"/"Albums").rglob("*.flac"))
    tags=read_audio(path,tools,cancel)[1]
    assert tags["label"]=="A" and tags["genre"]=="Jazz",tags
    before=path.stat().st_mtime_ns
    report,job=organize(pair,"Duplicates")
    assert report["unchanged"]==1 and report["duplicates"]==1 and path.stat().st_mtime_ns==before,report
    restricted=replace(settings,pcm_bits=16,dither="shibata")
    rows=preview_rows(items[:3],restricted)
    assert [r["source"] for r in rows if r["action"]=="blocked"]==[str(items[2].library_rel)]
    report,job=organize(items[:3],"Valid",restricted)
    assert report["written"]==2 and report["errors"]==1 and job.errors[0]["source"]==str(items[2].library_rel)
    profile=root/"Profiles"
    profile.mkdir()
    single=replace(items[0],namespace="")
    key=infer_track(single).legacy_key
    profile_path(a,profile).write_text(json.dumps({"tags":{key:{"genre":"Live"}}}),encoding="utf-8")
    assert load_profiles([single],profile)[1][infer_track(single).edit_key]["genre"]=="Live"
    assert not load_profiles(items,profile)[1]
    assert original=={i.path:hashlib.sha256(i.path.read_bytes()).digest() for i in items}
    result=dict(passed=True,incremental_scan=True,release_isolation=True,preview_matches_paths=True,
                duplicate_priority=True,unchanged_not_rewritten=True,invalid_dsp_isolated=True,
                legacy_profile_isolation=True,sources_unchanged=True)
    (root/"Test Result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",type=Path,required=True)
    run(parser.parse_args().root.resolve())
