"""Headless self-test: Moodle READ-only data + a DRY-RUN submission (sends nothing).

  python selftest.py            uses the cached Moodle data (no network)
  python selftest.py --refresh  runs a real read-only refresh first

Local data (data.json) is copied to a temp folder first; the real file is never written.
The submit mode is never set to "live" here.
"""
import io, sys, time, tempfile, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shutil
import bgu_manager as bm

# Work on a COPY of data.json in a temp folder: the self-test never writes the real local data or its backups.
_tmp = tempfile.mkdtemp(prefix="bgu-selftest-")
if bm.DATA_FILE.exists():
    shutil.copy2(bm.DATA_FILE, os.path.join(_tmp, "data.json"))
if bm.AGENT_FILE.exists():
    shutil.copy2(bm.AGENT_FILE, os.path.join(_tmp, "agent_instructions.md"))
bm.DATA_DIR = bm.Path(_tmp)
bm.DATA_FILE = bm.DATA_DIR / "data.json"
bm.AGENT_FILE = bm.DATA_DIR / "agent_instructions.md"
print("local data copy:", _tmp)

api = bm.Api()
if "--refresh" in sys.argv:
    t = time.time(); r = api.refresh(); print("refresh ok:", r["ok"], r.get("error"), f"{time.time()-t:.0f}s")
    d = r.get("data") or api.get_cached()
    print("warnings:", (d or {}).get("warnings"))
else:
    d = api.get_cached()
    print("using cache from", bm.s._dt(d.get("fetched")))
for cid, c in d["recordings"].items():
    kinds = {}
    for i in c["items"]: kinds[i["auto_kind"]] = kinds.get(i["auto_kind"], 0) + 1
    print("REC", d["courses"][cid], len(c["items"]), kinds, "portals", len(c["portals"]))
for cid, c in d["assignments"].items():
    print("ASG", d["courses"][cid], [(a["name"][:22], a["status"]) for a in c["assignments"] if a["status"] != "submitted"],
          "quizzes", [(q["name"][:14], q.get("due_source"), q.get("grade_pending")) for q in c["quizzes"]])
blob = str(d)
try:
    print("token leak:", bm.s._token() in blob, "| member list leak:", "submissiongroupmemberswhoneedtosubmit" in blob)
except bm.s.MoodleError as exc:
    print("token check skipped:", exc)

local = api.get_local()
prev_mode = local["settings"].get("submit_mode", "off")
target = next(a for c in d["assignments"].values() for a in c["assignments"]
              if not a.get("locked") and a["status"] != "submitted" and (a.get("file_limits") or {}).get("enabled"))
f = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False); f.write(b"%PDF-1.4 test"); f.close()


def set_mode_internal(mode):  # internal path, used only to set off/dryrun and to restore the user's previous mode
    return api._mutate(lambda dd: dd["settings"].__setitem__("submit_mode", mode))


try:
    print("not picked ->", api.submit_assignment(str(target["id"]), [f.name], True))
    api._picked = {api._norm(f.name): f.name}  # what pick_files would have stored
    set_mode_internal("off")
    print("mode off ->", api.submit_assignment(str(target["id"]), [f.name], True))
    set_mode_internal("dryrun")
    print("dryrun  ->", api.submit_assignment(str(target["id"]), [f.name], True))
    print("live without native dialog ->", api.set_submit_mode("live").get("settings", {}).get("submit_mode"))
finally:
    set_mode_internal(prev_mode)  # restore exactly what the user had chosen
    print("submit_mode restored to:", api.get_local()["settings"].get("submit_mode"))
    os.unlink(f.name)
print("open_url foreign ->", api.open_url("https://evil.example.com/"))
print("open_local outside ->", api.open_local(str(next(iter(api._courses()))), r"..\..\Windows\notepad.exe"))
