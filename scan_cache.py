"""Optional local index for ordinary audio. Never cache failed probes or manual edits."""
from contextlib import closing
from dataclasses import asdict
import json
import os
import sqlite3

from model import Profile, VERSION


def fingerprint(path, stat):
    return (os.path.normcase(str(path)), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, str(stat.st_ino), VERSION)


def connect(path):
    db = sqlite3.connect(path,timeout=1)
    db.execute("CREATE TABLE IF NOT EXISTS audio (path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, created INTEGER, fileid TEXT, version TEXT, data TEXT)")
    return db


def read_cache(path, files):
    if not path:return {}
    result = {}
    try:
        with closing(connect(path)) as db:
            keys = [os.path.normcase(str(p)) for p,_ in files]
            for start in range(0,len(keys),500):
                chunk = keys[start:start+500]
                for row in db.execute("SELECT * FROM audio WHERE path IN ("+",".join("?" for _ in chunk)+")",chunk):
                    result[row[:-1]]=row[-1]
    except (sqlite3.Error,OSError):
        return {}
    return result


def decode(data):
    profile,tags,cover = json.loads(data)
    if not isinstance(tags,dict) or not all(isinstance(v,str) for v in tags.values()):
        raise ValueError("Invalid cached tags")
    return Profile(**profile),tags,cover


def save_cache(path,updates):
    if not path or not updates:return
    try:
        with closing(connect(path)) as db, db:
            db.executemany("INSERT OR REPLACE INTO audio VALUES (?,?,?,?,?,?,?)",
                           ((*key,json.dumps((asdict(profile),tags,cover),ensure_ascii=False))
                            for key,profile,tags,cover in updates))
    except (sqlite3.Error,OSError):
        pass
