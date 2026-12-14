"""Stage teacher-owned handouts only. No checkout or execution of downloaded files."""
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8")


def files(rev):
    found = {}
    for entry in git("ls-tree", "-r", "-z", rev, "--", "materials/").split("\0"):
        if not entry:
            continue
        meta, name = entry.split("\t", 1)
        mode, kind, oid = meta.split()
        if (mode != "100644" or kind != "blob" or
                not re.fullmatch(r"materials/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:md|txt|csv|json|png|webp|html|js|css)", name)):
            sys.exit("Проверьте имя и тип файла в materials")
        found[name] = oid
    return found


def sync():
    source = git("rev-parse", "FETCH_HEAD^{commit}").strip()
    incoming, existing = files(source), files("HEAD")
    if "materials/README.md" not in incoming:
        sys.exit("В источнике нет оглавления")
    if git("status", "--porcelain"):
        sys.exit("Рабочее дерево содержит изменения")
    changes = []
    for path, oid in incoming.items():
        old = existing.get(path)
        if old == oid:
            continue
        if old:
            history = git("log", "--format=%H", source, "--", path).splitlines()
            if not any(old == git("rev-parse", "--verify", "--quiet", rev + ":" + path).strip()
                       for rev in history if git("ls-tree", rev, "--", path)):
                sys.exit("Ваша правка сохранена. Перенесите её в work и восстановите " + path)
        changes.append((path, oid))
    for path, oid in changes:
        git("update-index", "--add", "--cacheinfo", "100644", oid, path)
        print(path)
    print("Изменено файлов:", len(changes))


if __name__ == "__main__":
    sync()
