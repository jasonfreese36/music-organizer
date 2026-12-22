"""Shared release grouping, ordering and paths for the preview and writer."""
from collections import defaultdict
from pathlib import Path

from conversion import plan_audio
from model import match_name, normalize, number, year
from naming import album_folder, track_relative


def release_key(track):
    tags = track.tags
    return (str(track.source_group), match_name(tags.get("albumartist")),
            match_name(tags.get("album")), year(tags.get("date")), normalize(track.variant),
            match_name(tags.get("catalognumber")))


def releases(tracks, overrides=None):
    """Only infer a compilation for distinct track slots lacking an album artist."""
    overrides = overrides or {}
    candidates = defaultdict(list)
    groups = defaultdict(list)
    for track in tracks:
        track.tags.update(overrides.get(track.edit_key, {}))
        track.tags.update(track.source.edits)
        key = release_key(track)
        candidates[key[:1] + key[2:]].append(track)
    for members in candidates.values():
        slots = [(number(t.tags.get("discnumber"))[0] or 1, number(t.tags.get("tracknumber"))[0]) for t in members]
        if (len({match_name(t.tags.get("artist")) for t in members}) > 1
                and all(n for _, n in slots) and len(set(slots)) == len(slots)
                and not any(t.source.tags.get("albumartist") or overrides.get(t.edit_key, {}).get("albumartist")
                            or t.tags.get("albumartist") != t.tags.get("artist") for t in members)):
            for track in members:
                track.tags["albumartist"] = "Various Artists"
    for track in tracks:
        groups[release_key(track)].append(track)
    return list(groups.values())


def order_tracks(tracks):
    tracks.sort(key=lambda t: (number(t.tags.get("discnumber"))[0], number(t.tags.get("tracknumber"))[0], str(t.path)))
    discs = [number(t.tags.get("discnumber")) for t in tracks]
    return len({n or 1 for n, _ in discs}) > 1 or any(total > 1 for _, total in discs)


def output_path(track, settings, position, multidisc, folder):
    plan = plan_audio(track, settings)
    return plan, Path(folder) / track_relative(track, settings, plan, position, multidisc)


def layout(tracks, settings):
    multidisc = order_tracks(tracks)
    folder = album_folder(tracks[0], settings)
    for position, track in enumerate(tracks, 1):
        yield track, *output_path(track, settings, position, multidisc, folder)
