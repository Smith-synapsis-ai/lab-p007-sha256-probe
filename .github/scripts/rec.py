#!/usr/bin/env python3
"""Tiny result-record helper for the SHA-256 probe jobs (schema 1).

State lives in $RUNNER_TEMP/rec-state.json; the record is written to
$RUNNER_TEMP/result/result.json by `finish`.

  rec.py check NAME true|false DETAIL [--main]
  rec.py eq    NAME A B [--main]          ok if A == B (and A non-empty)
  rec.py hex64 NAME VALUE [--main]        ok if VALUE is 64 lowercase hex
  rec.py run   NAME [--main] -- CMD ...   ok if CMD exits 0; detail = last output line
  rec.py note  TEXT                       add a sentence to evidence
  rec.py status STATUS TEXT               force a status (pending/error/...) with evidence
  rec.py set   KEY VALUE                  set a record field (e.g. subject_version)
  rec.py action OWNER/REPO@MAJOR          resolve the exact release behind a major tag
  rec.py finish                           write result.json (env P_* gives the fields)
  rec.py verdict                          exit 1 when status is fail
"""
import json, os, re, subprocess, sys, datetime

TMP = os.environ.get("RUNNER_TEMP", "/tmp")
STATE = os.path.join(TMP, "rec-state.json")
OUTDIR = os.path.join(TMP, "result")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def load():
    try:
        with open(STATE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"checks": [], "notes": [], "fields": {}, "status": None}


def save(s):
    with open(STATE, "w") as f:
        json.dump(s, f)


def short(v, n=300):
    v = (v or "").strip()
    return v if len(v) <= n else v[: n - 1] + "…"


def add_check(name, ok, detail, main):
    s = load()
    s["checks"].append({"name": name, "ok": bool(ok), "detail": short(detail), "main": main})
    save(s)
    print(("PASS " if ok else "FAIL ") + name + " :: " + short(detail, 200))


def resolve_action(spec):
    repo, major = spec.split("@", 1)
    try:
        out = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/{repo}.git"],
                             capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return major
    peeled = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        name = ref[len("refs/tags/"):]
        if name.endswith("^{}"):
            peeled[name[:-3]] = sha
        else:
            peeled.setdefault(name, sha)
    target = peeled.get(major)
    if not target:
        return major
    if re.match(r"^v?\d+\.\d+\.\d+$", major):
        return major
    cands = [t for t, sh in peeled.items() if sh == target and t != major and t.startswith(major + ".")]
    if not cands:
        cands = [t for t, sh in peeled.items() if sh == target and t != major and re.match(r"^v?\d+\.\d+", t)]
    if not cands:
        return f"{major} ({target[:12]})"
    cands.sort(key=lambda t: [int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", t.lstrip("v"))])
    return cands[-1]


def git_version():
    try:
        v = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout
        return v.strip().replace("git version ", "")
    except Exception:
        return None


def runner():
    img = os.environ.get("ImageOS", "")
    m = re.match(r"ubuntu(\d\d)", img)
    if m:
        return f"ubuntu-{m.group(1)}.04"
    return img or os.environ.get("RUNNER_OS", "unknown")


def finish():
    s = load()
    e = os.environ
    checks = s["checks"]
    outcome = e.get("P_STEP_OUTCOME", "success")
    failed = [c for c in checks if not c["ok"]]
    main_failed = [c for c in failed if c.get("main")]
    notes = list(s["notes"])
    if s["status"]:
        status = s["status"]
    elif not checks:
        status = "error"
        notes.insert(0, f"The probe step ended ({outcome}) before recording any check, so there is no verdict.")
    elif main_failed:
        status = e.get("P_MAINFAIL", "fail")
    elif failed:
        status = "partial"
    elif outcome not in ("success", "", "skipped"):
        status = "error"
        notes.insert(0, f"All recorded checks passed but the probe step ended with '{outcome}'.")
    else:
        status = "pass"
    if not notes:
        if failed:
            notes = ["Failed: " + "; ".join(f"{c['name']}: {c['detail']}" for c in failed[:3]) + "."]
        else:
            notes = [f"All {len(checks)} checks passed: " + "; ".join(c["name"] for c in checks) + "."]
    elif failed and status in ("fail", "partial") and not any("Failed:" in n for n in notes):
        notes.append("Failed: " + "; ".join(f"{c['name']}: {c['detail']}" for c in failed[:3]) + ".")
    f = s["fields"]
    server, repo, run = e.get("GITHUB_SERVER_URL", "https://github.com"), e.get("GITHUB_REPOSITORY", ""), e.get("GITHUB_RUN_ID", "")
    rec = {
        "schema": 1,
        "id": e["P_ID"],
        "name": e.get("P_NAME", e["P_ID"]),
        "kind": e.get("P_KIND", "action"),
        "category": e.get("P_CATEGORY", "GitHub Actions" if e.get("P_KIND", "action") == "action" else "GitHub platform"),
        "homepage": e.get("P_HOMEPAGE"),
        "subject_version": f.get("subject_version") or e.get("P_VERSION") or "unknown",
        "status": status,
        "tested": e.get("P_TESTED", ""),
        "evidence": short(" ".join(notes), 900),
        "checks": [{"name": c["name"], "ok": c["ok"], "detail": c["detail"]} for c in checks],
        "upstream": [u for u in e.get("P_UPSTREAM", "").split() if u],
        "qnighy": e.get("P_QNIGHY") or None,
        "run_url": f"{server}/{repo}/actions/runs/{run}",
        "runner": runner(),
        "git_version": git_version(),
        "checked_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    os.makedirs(OUTDIR, exist_ok=True)
    with open(os.path.join(OUTDIR, "result.json"), "w") as fh:
        json.dump(rec, fh, indent=2)
    s["final"] = status
    save(s)
    print(json.dumps(rec, indent=2))
    step_summary = e.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a") as fh:
            fh.write(f"### {rec['id']}: **{status}**\n\n{rec['evidence']}\n\n")
            for c in rec["checks"]:
                fh.write(f"- {'PASS' if c['ok'] else 'FAIL'} {c['name']}: `{c['detail'][:150]}`\n")


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    main_flag = "--main" in args
    if cmd == "run":
        i = args.index("--")
        name = args[0]
        proc = subprocess.run(args[i + 1:], capture_output=True, text=True)
        out = (proc.stdout + proc.stderr).strip()
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        last = [l for l in out.splitlines() if l.strip()]
        if proc.returncode == 0:
            detail = "exit 0" + (": " + last[-1] if last else "")
        else:
            errs = [l for l in last if re.search(r"(fatal|error|Error|ERROR|invalid|Invalid|failed)", l)]
            detail = f"exit {proc.returncode}: " + (errs[0] if errs else (last[-1] if last else ""))
        add_check(name, proc.returncode == 0, detail, main_flag)
        return 0
    args = [a for a in args if a != "--main"]
    if cmd == "check":
        add_check(args[0], args[1].lower() == "true", args[2] if len(args) > 2 else "", main_flag)
    elif cmd == "eq":
        a, b = args[1], args[2]
        add_check(args[0], a == b and a != "", f"{a} == {b}" if a == b else f"{a!r} != {b!r}", main_flag)
    elif cmd == "hex64":
        v = args[1].strip()
        add_check(args[0], bool(HEX64.match(v)), f"{v} ({len(v)} chars)", main_flag)
    elif cmd == "note":
        s = load(); s["notes"].append(args[0]); save(s)
    elif cmd == "status":
        s = load(); s["status"] = args[0]; s["notes"].insert(0, args[1]); save(s)
    elif cmd == "set":
        s = load(); s["fields"][args[0]] = args[1]; save(s)
    elif cmd == "action":
        v = resolve_action(args[0])
        s = load(); s["fields"]["subject_version"] = v; save(s)
        print(v)
    elif cmd == "finish":
        finish()
    elif cmd == "verdict":
        s = load()
        if s.get("final") == "fail":
            print("::error::probe status is fail")
            return 1
    else:
        print("unknown command", cmd)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
