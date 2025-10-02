#!/usr/bin/env python3
"""Compare a sysupgrade archive with device metadata without extracting files."""

import argparse
import csv
import hashlib
from pathlib import Path
import re
import sys
import tarfile


def router_path(name):
    name = name.removeprefix("./").removeprefix("/").rstrip("/")
    if (not name or any(x in {"", ".", ".."} for x in name.split("/"))
            or any(x in name for x in "\t\r\n\0")):
        raise ValueError(f"invalid router path: {name!r}")
    return "/" + name


def archive_records(archive):
    seen = set()
    for member in archive:
        name = router_path(member.name)
        if name in seen:
            raise ValueError(f"duplicate archive member: {name!r}")
        seen.add(name)
        if member.isfile():
            with archive.extractfile(member) as source:
                digest = hashlib.sha256()
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
                signature = "f:" + digest.hexdigest()
            kind = "文件"
        elif member.issym():
            signature = "l:" + hashlib.sha256(
                member.linkname.encode("utf-8", "surrogateescape")
            ).hexdigest()
            kind = "符号链接"
        else:
            kind, signature = "其他", None
        yield name, member.size, kind, signature


def snapshot_records(path):
    if path is None:
        return {}
    records = {}
    for line in path.read_text().splitlines():
        fields = line.split("\t")
        if len(fields) != 3 or not all(
            re.fullmatch(r"-|[fl]:[0-9a-f]{64}", value) for value in fields[1:]
        ):
            raise ValueError("expected path, live signature and ROM signature in snapshot TSV")
        name = router_path(fields[0])
        if name in records:
            raise ValueError(f"duplicate snapshot path: {name!r}")
        records[name] = fields[1:]
    return records


def package_owners(path):
    if path is None:
        return {}
    owners = {}
    for record in path.read_text().split("\n\n"):
        package, folder = "", ""
        for line in record.splitlines():
            if line.startswith("P:"):
                package = line[2:]
            elif line.startswith("F:"):
                folder = line[2:]
            elif package and line.startswith("R:"):
                name = router_path("/".join(filter(None, (folder, line[2:]))))
                owners.setdefault(name, set()).add(package)
    return owners


def keep_rules(path):
    if path is None:
        return []
    rules, source = [], None
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith("@@ "):
            source = router_path(line[3:])
        elif line.startswith("/") and source is not None:
            rules.append((router_path(line), source))
    return rules


def compare(archived, online):
    if online is None:
        return "未采集"
    if archived is None:
        return "类型未比较"
    if online == "-":
        return "无对应文件或链接"
    return "一致" if archived == online else "不同"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--snapshots", type=Path)
    parser.add_argument("--reduced-list", type=Path)
    parser.add_argument("--apk-db", type=Path)
    parser.add_argument("--keep-rules", type=Path)
    args = parser.parse_args()
    try:
        snapshots = snapshot_records(args.snapshots)
        owners = package_owners(args.apk_db)
        rules = keep_rules(args.keep_rules)
        reduced = None if args.reduced_list is None else {
            router_path(line) for line in args.reduced_list.read_text().splitlines() if line
        }
        with tarfile.open(args.archive, "r:*") as archive:
            records = list(archive_records(archive))
    except (OSError, ValueError, tarfile.TarError) as err:
        parser.exit(1, f"reconcile: {err}\n")
    writer = csv.writer(sys.stdout)
    writer.writerow(["路径", "类型", "字节", "APK 归属", "匹配的 keep 规则来源",
                     "与在线快照对照", "与 ROM 对照", "-u 列表中"])
    for name, size, kind, signature in records:
        live, rom = snapshots.get(name, (None, None))
        matching = {source for prefix, source in rules
                    if name == prefix or name.startswith(prefix + "/")}
        # `-l` enumerates source files only, not archive-generated members.
        listed = "未采集" if reduced is None else "是" if name in reduced else "否"
        writer.writerow([name, kind, size, "、".join(sorted(owners.get(name, ()))),
                         "、".join(sorted(matching)), compare(signature, live),
                         compare(signature, rom), listed])


if __name__ == "__main__":
    main()
