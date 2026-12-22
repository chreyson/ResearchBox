"""Portable backups for an idle ResearchBox installation."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import store
from .store import DB, Call, Paper, Provider, Recommendations, cipher, setup


def dump(db, cls):
    return [
        {c.name: getattr(r, c.name) for c in cls.__table__.columns}
        for r in db.query(cls)
    ]


def backup(path):
    with DB() as db:
        papers = dump(db, Paper)
        if any(p["status"] == "downloading" for p in papers):
            raise ValueError("请等待下载完成")
        payload = {
            "version": 1,
            "papers": papers,
            "ocr_pages": dump(db, store.OcrPage),
            "providers": dump(db, Provider),
            "calls": dump(db, Call),
            "recommendations": dump(db, Recommendations),
        }
        for row in payload["calls"]:
            row.pop("id")
        with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
            for p in papers:
                if p["digest"]:
                    name = p["digest"] + ".pdf"
                    archive.write(store.PDF / name, name)
            archive.writestr("records.json", json.dumps(payload, ensure_ascii=False))
    print("已备份。请单独保管原有 master.key 或 MASTER_KEY。")


def restore(path):
    with DB.begin() as db, ZipFile(path) as archive:
        if any(db.query(t).first() for t in [Paper, Provider, Call, Recommendations]):
            raise ValueError("请恢复至空数据库")
        payload = json.loads(archive.read("records.json"))
        if payload["version"] != 1:
            raise ValueError("不支持的备份版本")
        for row in payload.get("recommendations", []):
            db.add(Recommendations(**row))
        for row in payload["providers"]:
            if row["secret"]:
                cipher().decrypt(row["secret"].encode())
            db.add(Provider(**row))
        for row in payload["calls"]:
            db.add(Call(**row))
        for p in payload["papers"]:
            digest = p["digest"]
            if digest:
                if not re.fullmatch("[a-f0-9]{64}", digest):
                    raise ValueError("文件名错误")
                name = digest + ".pdf"
                data = archive.read(name)
                if sha256(data).hexdigest() != digest:
                    raise ValueError("PDF 校验失败")
                dest = store.PDF / name
                if dest.exists() and sha256(dest.read_bytes()).hexdigest() != digest:
                    raise ValueError("文件冲突")
                if not dest.exists():
                    dest.write_bytes(data)
            db.add(Paper(**p))
        for row in payload.get("ocr_pages", []):
            db.add(store.OcrPage(**row))
    print("已恢复。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    setup()
    (backup if args.action == "backup" else restore)(args.archive)
