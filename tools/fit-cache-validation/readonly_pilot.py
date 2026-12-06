"""Exercise actual provider reads/publication against three newly created read-only installations."""
import argparse
import contextlib
import csv
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


def check(value, message):
    if not value:
        raise RuntimeError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def windows_ntfs(path):
    vol = ctypes.create_unicode_buffer(1024)
    name = ctypes.create_unicode_buffer(64)
    kernel = ctypes.windll.kernel32
    check(kernel.GetVolumePathNameW(str(path), vol, len(vol)), "Cannot resolve test volume")
    check(kernel.GetVolumeInformationW(vol.value, None, 0, None, None, None, name, len(name)), "Cannot read test volume")
    check(name.value.upper() == "NTFS", "The Windows ACL trial requires NTFS")


@contextlib.contextmanager
def locked(install, platform, state):
    if platform == "windows":
        enc = "oem"
        raw = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"], encoding=enc)
        sid = next(csv.reader([raw.strip()]))[-1]
        check(sid.startswith("S-1-"), "Expected a numeric current-user SID")
        backup = install.parent / "original-acl.txt"
        def acl(*args):
            subprocess.run(["icacls", *args], cwd=install.parent, check=True, stdout=subprocess.PIPE)
        acl(install.name, "/save", str(backup), "/T", "/Q")
        state["restored"]=False
        try:
            acl(install.name, "/deny", "*"+sid+":(OI)(CI)(WD,AD,WEA,WA,DC,DE)", "/T", "/Q")
            yield "NTFS current-user DENY create/write/delete (saved DACLs)"
        finally:
            acl(".", "/restore", str(backup), "/Q")
            state["restored"]=True
    else:
        nodes = [install, *install.rglob("*")]
        modes = {p:stat.S_IMODE(p.stat().st_mode) for p in nodes}
        state["restored"]=False
        try:
            for p in reversed(nodes):
                p.chmod(0o555 if p.is_dir() else 0o444)
            yield "POSIX 0555/0444, non-root owner"
        finally:
            for p, mode in modes.items():
                p.chmod(mode)
            state["restored"]=True


def blocked(operation):
    try:
        operation()
    except PermissionError:
        return
    raise RuntimeError("Write ACL was ineffective")


def enforced(install):
    count = 0
    for directory in [install, *[p for p in install.rglob("*") if p.is_dir()]]:
        blocked(lambda: (directory/"must-never-exist.tmp").write_bytes(b"control"))
        blocked(lambda: (directory/"must-never-exist").mkdir())
        count += 2
    for p in install.rglob("*"):
        if p.is_file():
            blocked(lambda: p.open("r+b").close())
            count += 1
    return count


def snapshot(install):
    return {p.relative_to(install).as_posix():digest(p) if p.is_file() else "directory"
            for p in sorted(install.rglob("*"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).parent)
    parser.add_argument("--work", type=Path, required=True, help="A new, previously nonexistent private folder")
    parser.add_argument("--platform", choices=["windows", "linux"], required=True)
    parser.add_argument("--dotnet", default="dotnet")
    a = parser.parse_args()
    win = a.platform=="windows"
    check(sys.platform==("win32" if win else "linux"), "Platform label does not match host")
    if not win:
        check(os.geteuid()!=0, "Run the Linux control as an ordinary non-root account")
    kit, work = a.kit.resolve(), a.work.resolve()
    index=json.loads((kit/"kit.json").read_text())
    for path, sha in index["files"].items():
        check(digest(kit/path)==sha, "Kit checksum mismatch for "+path)
    work.mkdir(parents=True,exist_ok=False)
    if win:
        windows_ntfs(work)
    payload=work/"private-fixtures"
    payload.mkdir()
    state={"restored":True}
    rows=[]
    try:
        exe=kit/"candidate"/"Runner.dll"
        fixture=kit/"independent"
        base=payload/"source"
        src=base/"ClothingFitCache59"/"fits.sqlite3"
        src.parent.mkdir(parents=True)
        shutil.copyfile(fixture/"selected.sqlite3",src)
        for mode in ("with-sidecars","main-only","empty"):
            case=payload/mode
            install=case/"install"
            install.mkdir(parents=True)
            dirs=[case/("profile-"+n) for n in ("A","B")]
            for d in dirs:
                d.mkdir()
            cache=install/"ClothingFitCache59"
            if mode!="empty":
                cache.mkdir()
                if mode=="main-only":
                    shutil.copyfile(src,cache/"fits.sqlite3")
                else:
                    subprocess.run([a.dotnet,exe,"acl","prepare",src,cache],check=True)
            before=snapshot(install)
            with locked(install,a.platform,state) as control:
                denials=enforced(install)
                cmd=[a.dotnet,exe,"acl","probe",install,fixture,base,mode,*dirs,a.platform]
                raw=subprocess.check_output(cmd,text=True)
                observed=json.loads(raw.splitlines()[-1])
                check(len(observed["profiles"])==2 and observed["profiles"][0]["reads"]==observed["profiles"][1]["reads"],
                      "Different profile outcomes")
                check(snapshot(install)==before,"Install bytes or list changed while read-only")
                check(all(not list(d.iterdir()) for d in dirs),"External cache created under profile")
            probe=install/"restored.test"
            probe.write_bytes(b"restored")
            probe.unlink()
            rows.append(dict(mode=mode,control=control,deniedProbes=denials,originalFiles=before,
                             nonemptyProfiles=0,restored=True,observed=observed))
    finally:
        if state["restored"]:
            shutil.rmtree(payload)
        report=dict(platform=a.platform,cases=rows,privateFixturesRemoved=not payload.exists())
        (work/"readonly.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))


if __name__=="__main__":
    main()
