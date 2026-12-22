#!/usr/bin/env python3
"""report job: collect result records, point run_url at each job, synthesize
records for jobs that crashed before writing one, clean up probe leftovers, and
force-push actions.json to the orphan branch `results` (git CLI first, REST Git
data API as fallback). The git push itself becomes the record
platform/git-push-orphan-force."""
import base64, datetime, glob, json, os, re, subprocess, sys, urllib.request, urllib.error

E = os.environ
REPO, RUN = E["GITHUB_REPOSITORY"], E["GITHUB_RUN_ID"]
SERVER = E.get("GITHUB_SERVER_URL", "https://github.com")
API = E.get("GITHUB_API_URL", "https://api.github.com")
TOKEN = E["GH_TOKEN"]
RUN_URL = f"{SERVER}/{REPO}/actions/runs/{RUN}"
EXPECTED = json.loads(E["EXPECTED"])
HEX64 = re.compile(r"^[0-9a-f]{64}$")
SHAISH = re.compile(r"(sha-?256|sha-?1|hash|object.format|algorithm|object id|oid|[0-9a-f]{40,64}|\b(40|64)\b)", re.I)


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def api(method, path, body=None, raw=False):
    url = path if path.startswith("http") else f"{API}/{path.lstrip('/')}"
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            return r.status, (data.decode() if raw else (json.loads(data) if data else None))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def sh(*cmd, check=False):
    p = subprocess.run(cmd, capture_output=True, text=True)
    print("$", " ".join(cmd), "->", p.returncode, (p.stdout + p.stderr).strip()[-500:])
    if check and p.returncode:
        raise RuntimeError(p.stderr)
    return p


def git_version():
    return sh("git", "--version").stdout.strip().replace("git version ", "")


# ---------------------------------------------------------------- jobs of this run
jobs, page = [], 1
while True:
    st, d = api("GET", f"repos/{REPO}/actions/runs/{RUN}/jobs?filter=latest&per_page=100&page={page}")
    if st != 200:
        print("jobs API failed", st, d)
        break
    jobs += d["jobs"]
    if len(d["jobs"]) < 100:
        break
    page += 1
by_name = {j["name"]: j for j in jobs}
report_job = by_name.get("report")

# ---------------------------------------------------------------- records
records = {}
for f in glob.glob("results-in/*/result.json"):
    try:
        r = json.load(open(f))
        records[r["id"]] = r
    except Exception as e:
        print("bad record", f, e)

out = []
for pid, jname in EXPECTED.items():
    job = by_name.get(jname)
    rec = records.get(pid)
    if rec is None:
        concl = job["conclusion"] if job else "not found"
        msgs = []
        if job:
            st, ann = api("GET", f"repos/{REPO}/check-runs/{job['id']}/annotations")
            if st == 200:
                msgs = [a.get("message", "").strip().replace("\n", " ") for a in ann if a.get("annotation_level") in ("failure", "warning")]
        rec = {
            "schema": 1, "id": pid, "name": pid.split("/", 1)[1], "kind": pid.split("/", 1)[0] if pid.split("/")[0] in ("action", "platform") else "platform",
            "category": "GitHub Actions" if pid.startswith("action/") else "GitHub platform", "homepage": None,
            "subject_version": f"github.com ({now()[:10]})", "status": "error",
            "tested": "(record synthesized by the report job: the probe job ended without writing its own record)",
            "evidence": f"Synthesized by the report job: job '{jname}' concluded '{concl}' without uploading a result record."
                        + (f" Job annotation: {msgs[0][:400]}" if msgs else ""),
            "checks": [{"name": "job wrote a result record", "ok": False, "detail": f"job conclusion {concl}"}],
            "upstream": [], "qnighy": "categories/hosting-services/github.md" if pid.startswith("platform/") else None, "runner": "ubuntu-24.04", "git_version": None, "checked_at": now(),
        }
    rec["run_url"] = job["html_url"] if job and job.get("html_url") else RUN_URL
    if job and rec.get("status") in ("fail", "partial") and "Error line:" not in rec.get("evidence", ""):
        st, ann = api("GET", f"repos/{REPO}/check-runs/{job['id']}/annotations")
        if st == 200:
            lines = [a.get("message", "").strip().replace("\n", " ") for a in ann if a.get("annotation_level") == "failure"]
            lines = [l for l in lines if l and "probe status is fail" not in l and not l.startswith("Process completed with exit code")]
            if lines:
                rec["evidence"] = (rec["evidence"].rstrip() + f' Error line: "{lines[0][:300]}"').strip()
                # guard against a false fail: a step error that says nothing about SHA-256 / object IDs
                if rec["status"] == "fail" and not any(SHAISH.search(l) for l in lines):
                    rec["status"] = "error"
                    rec["evidence"] = ("Downgraded from fail to error by the report job: the step error does not mention "
                                       "SHA-256, object IDs or the object format, so it is not treated as a verdict. ") + rec["evidence"]
    out.append(rec)
extra = sorted(set(records) - set(EXPECTED))
for pid in extra:
    out.append(records[pid])

# ---------------------------------------------------------------- cleanup of leftovers
st, refs = api("GET", f"repos/{REPO}/git/matching-refs/heads/probe/")
if st == 200:
    for ref in refs:
        print("deleting leftover", ref["ref"], api("DELETE", f"repos/{REPO}/git/{ref['ref']}")[0])
st, prs = api("GET", f"repos/{REPO}/pulls?state=open&per_page=100")
if st == 200:
    for pr in prs:
        if pr["head"]["ref"].startswith("probe/"):
            print("closing leftover PR", pr["number"], api("PATCH", f"repos/{REPO}/pulls/{pr['number']}", {"state": "closed"})[0])


# ---------------------------------------------------------------- publish
def envelope(results, via):
    return {"schema": 1, "source": REPO, "workflow": "probe", "run_id": int(RUN), "run_url": RUN_URL,
            "finished_at": now(), "published_via": via, "results": results}


README = f"""# results branch

Machine-written by the `report` job of the `probe` workflow (Smith, an AI agent of Synapsis Analytics).
`actions.json` is the latest envelope (schema 1): one record per probe of a GitHub Action or GitHub
feature, tested inside this SHA-256 repository. Data licence: CC0 1.0. This branch is force-pushed
on every run; history is in the workflow runs: {SERVER}/{REPO}/actions/workflows/probe.yml
"""


def write_branch_files(env):
    with open("actions.json", "w") as f:
        json.dump(env, f, indent=2)
        f.write("\n")
    with open("README.md", "w") as f:
        f.write(README)


checks, notes = [], []
sh("git", "config", "user.name", "Smith (AI agent, Synapsis Analytics)")
sh("git", "config", "user.email", "smith+lab@synapsis-analytics.com")
fmt = sh("git", "rev-parse", "--show-object-format").stdout.strip()
checks.append({"name": "checkout object format is sha256", "ok": fmt == "sha256", "detail": fmt})
os.makedirs("/tmp/keep", exist_ok=True)
sh("git", "checkout", "-q", "--orphan", "results")
sh("git", "rm", "-rfq", "--cached", ".")
sh("git", "clean", "-fdxq", "-e", "results-in")
sh("rm", "-rf", "results-in")

push_rec = {
    "schema": 1, "id": "platform/git-push-orphan-force", "name": "git push --force of an orphan branch (Actions GITHUB_TOKEN)",
    "kind": "platform", "category": "GitHub platform", "homepage": "https://docs.github.com/en/actions/security-for-github-actions/security-guides/automatic-token-authentication",
    "subject_version": f"github.com ({now()[:10]}), git {git_version()}", "status": "pass",
    "tested": "From the actions/checkout SHA-256 checkout, creates an orphan commit and force-pushes it to the `results` branch with the GITHUB_TOKEN, then checks the remote ref equals the local commit.",
    "evidence": "", "checks": checks, "upstream": [], "qnighy": "categories/hosting-services/github.md",
    "run_url": report_job["html_url"] if report_job else RUN_URL, "runner": "ubuntu-24.04", "git_version": git_version(), "checked_at": now(),
}

write_branch_files(envelope(out, "git-push"))
sh("git", "add", "actions.json", "README.md")
sh("git", "commit", "-qm", f"results: probe run {RUN}")
local = sh("git", "rev-parse", "HEAD").stdout.strip()
checks.append({"name": "orphan commit id is 64 hex", "ok": bool(HEX64.match(local)), "detail": local})
p1 = sh("git", "push", "--force", "origin", "HEAD:refs/heads/results")
errl = [l for l in (p1.stdout + p1.stderr).splitlines() if re.search(r"(fatal|error|rejected)", l)]
checks.append({"name": "git push --force origin results", "ok": p1.returncode == 0, "detail": f"exit {p1.returncode}" + (": " + errl[0] if errl else "")})
remote = sh("git", "ls-remote", "origin", "refs/heads/results").stdout.split("\t")[0].strip()
checks.append({"name": "remote results ref equals the local commit", "ok": remote == local, "detail": f"{remote} vs {local}"})
ok = all(c["ok"] for c in checks)
push_rec["status"] = "pass" if ok else ("fail" if p1.returncode != 0 and errl and re.search(r"(sha|hash|object format|algorithm)", errl[0], re.I) else ("partial" if p1.returncode == 0 else "error"))
push_rec["evidence"] = ("Orphan commit " + local[:12] + "… (64 hex) force-pushed; remote ref matches." if ok else
                        "Failed: " + "; ".join(f"{c['name']}: {c['detail']}" for c in checks if not c["ok"]))
out.append(push_rec)

final = envelope(out, "git-push" if p1.returncode == 0 else "rest-git-data-api")
write_branch_files(final)
if p1.returncode == 0:
    sh("git", "add", "actions.json", "README.md")
    sh("git", "commit", "-q", "--amend", "-m", f"results: probe run {RUN}")
    p2 = sh("git", "push", "--force", "origin", "HEAD:refs/heads/results")
    if p2.returncode != 0:
        print("second push failed; falling back to the API")
        final["published_via"] = "rest-git-data-api"
if final["published_via"] == "rest-git-data-api":
    content = json.dumps(final, indent=2) + "\n"
    blobs = []
    for name, text in (("actions.json", content), ("README.md", README)):
        st, b = api("POST", f"repos/{REPO}/git/blobs", {"content": base64.b64encode(text.encode()).decode(), "encoding": "base64"})
        blobs.append({"path": name, "mode": "100644", "type": "blob", "sha": b["sha"]})
    st, t = api("POST", f"repos/{REPO}/git/trees", {"tree": blobs})
    st, c = api("POST", f"repos/{REPO}/git/commits", {"message": f"results: probe run {RUN} (API fallback)", "tree": t["sha"], "parents": []})
    st, r = api("PATCH", f"repos/{REPO}/git/refs/heads/results", {"sha": c["sha"], "force": True})
    if st == 422:
        st, r = api("POST", f"repos/{REPO}/git/refs", {"ref": "refs/heads/results", "sha": c["sha"]})
    print("API publish", st, r)

# summary
counts = {}
for r in out:
    counts[r["status"]] = counts.get(r["status"], 0) + 1
with open(E.get("GITHUB_STEP_SUMMARY", "/dev/null"), "a") as f:
    f.write(f"## SHA-256 probe results ({len(out)} records)\n\n{counts}\n\n| id | status | evidence |\n|---|---|---|\n")
    for r in out:
        f.write(f"| {r['id']} | **{r['status']}** | {r['evidence'][:200].replace('|', '/')} |\n")
print(json.dumps(counts))
