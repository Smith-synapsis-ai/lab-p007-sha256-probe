#!/usr/bin/env python3
"""Generates .github/workflows/probe.yml from the probe list below.

Run: python3 tools/gen_probe.py   (from the repo root)
Each probe = one job named `probe <id>` with a common head (fetch rec.py, resolve
the Action's exact release) and a common tail (write record, upload it, fail the
job when the status is fail).
"""
import json, re, textwrap, pathlib

ROOT = "f574b8a0c8395b802bb62c5b75825cd2463ba8df7e52010ff4cd5789f4f4d632"   # first commit
PIN = "f4fb9e4d69dd68b35526369e59296ee706fcae007c717c2dca829783e30d6656"    # commit that has .github/actions/hello (tag probe-pin-v1)
RPIN = "17a72b8fb26d3d1dd3c5b091147ccf0482bc714610a522da06ab5ab2d2eaa3fd"   # first commit with a valid reusable-hello.yml
REPO = "Smith-synapsis-ai/lab-p007-sha256-probe"
RUNS_ON = "ubuntu-24.04"
SECOND_SLOT = "13 10 * * *"   # exits early when today's results exist (see the gate job)
GIT_ID = 'git config --global user.name "Smith (AI agent, Synapsis Analytics)"; git config --global user.email "smith+lab@synapsis-analytics.com"'

P = []

def probe(id, name, homepage, tested, steps, perms=None, action=None, version=None, kind=None,
          extra=None, mainfail="fail", qnighy=None, upstream=None):
    P.append(dict(id=id, name=name, homepage=homepage, tested=tested, steps=steps, perms=perms or {},
                  action=action, version=version, kind=kind or id.split("/")[0], extra=extra or "",
                  mainfail=mainfail, qnighy=qnighy, upstream=upstream or []))

R = 'R="python3 $RUNNER_TEMP/rec.py"\n'

# ---------------------------------------------------------------- actions/checkout
probe("action/actions-checkout", "actions/checkout", "https://github.com/actions/checkout",
      "Checks out this SHA-256 repo with the default fetch depth (1) and compares HEAD with GITHUB_SHA, then runs git log and git fsck.",
      action="actions/checkout@v7", steps=r"""
- uses: actions/checkout@v7
  id: co
  continue-on-error: true
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "checkout step succeeded" "${{ steps.co.outcome == 'success' }}" "outcome ${{ steps.co.outcome }}" --main
    $R eq "object format is sha256" "$(git rev-parse --show-object-format 2>&1)" sha256 --main
    H=$(git rev-parse HEAD 2>&1)
    $R hex64 "HEAD is 64 hex characters" "$H" --main
    $R eq "HEAD equals GITHUB_SHA" "$H" "$GITHUB_SHA" --main
    $R eq "clone is shallow (default depth 1)" "$(git rev-parse --is-shallow-repository)" true
    $R hex64 "HEAD^{tree} is 64 hex" "$(git rev-parse 'HEAD^{tree}' 2>&1)"
    $R run "git log -1" -- git log -1 --format='%H %s'
    $R run "git fsck" -- git fsck --no-progress
    $R run "git status clean" -- git status --porcelain=v2 --branch
""")

probe("action/actions-checkout-full-history", "actions/checkout (fetch-depth: 0, fetch-tags)", "https://github.com/actions/checkout",
      "Checks out the full history with tags (fetch-depth: 0, fetch-tags: true) and walks it back to the root commit; resolves an annotated tag.",
      action="actions/checkout@v7", steps=r"""
- uses: actions/checkout@v7
  id: co
  continue-on-error: true
  with:
    fetch-depth: 0
    fetch-tags: true
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "checkout step succeeded" "${{ steps.co.outcome == 'success' }}" "outcome ${{ steps.co.outcome }}" --main
    $R eq "HEAD equals GITHUB_SHA" "$(git rev-parse HEAD 2>&1)" "$GITHUB_SHA" --main
    $R eq "clone is not shallow" "$(git rev-parse --is-shallow-repository)" false --main
    $R eq "history walk reaches the root commit" "$(git rev-list --max-parents=0 HEAD 2>&1)" "__ROOT__" --main
    $R note "rev-list --count HEAD = $(git rev-list --count HEAD)."
    $R eq "tag probe-pin-v1 was fetched and peels to its commit" "$(git rev-parse 'probe-pin-v1^{commit}' 2>&1)" "__PIN__" --main
    $R eq "annotated tag object id equals ls-remote" "$(git rev-parse probe-pin-v1 2>&1)" "$(git ls-remote origin refs/tags/probe-pin-v1 | cut -f1)"
    $R run "git describe --tags" -- git describe --tags --always
    $R run "git fsck --full" -- git fsck --full --no-progress
    $R run "git merge-base HEAD root" -- git merge-base HEAD __ROOT__
""")

probe("action/actions-checkout-ref-sha", "actions/checkout (ref: 64-char SHA)", "https://github.com/actions/checkout",
      "Checks out an older commit by passing its full 64-character SHA as `ref:` and verifies HEAD and the file list of that commit.",
      action="actions/checkout@v7", steps=r"""
- uses: actions/checkout@v7
  id: co
  continue-on-error: true
  with:
    ref: __ROOT__
    path: old
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "checkout step succeeded" "${{ steps.co.outcome == 'success' }}" "outcome ${{ steps.co.outcome }}" --main
    cd old
    $R eq "HEAD equals the requested 64-char ref" "$(git rev-parse HEAD 2>&1)" "__ROOT__" --main
    $R eq "files are the ones of that commit" "$(git ls-files | tr '\n' ' ')" "README.md " --main
    $R eq "HEAD is detached" "$(git symbolic-ref -q HEAD || echo detached)" detached
    $R run "git fsck" -- git fsck --no-progress
""")

probe("action/actions-checkout-submodules", "actions/checkout (submodules: true)", "https://github.com/actions/checkout",
      "Checks out a branch whose tree has a SHA-256 submodule (gitlink) with `submodules: true` and checks the submodule HEAD equals the 64-char gitlink.",
      action="actions/checkout@v7", steps=r"""
- uses: actions/checkout@v7
  id: co
  continue-on-error: true
  with:
    ref: fixture/submodule
    submodules: true
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "checkout step succeeded" "${{ steps.co.outcome == 'success' }}" "outcome ${{ steps.co.outcome }}" --main
    GL=$(git ls-tree HEAD sub 2>&1 | awk '{print $3}')
    $R hex64 "gitlink in the tree is 64 hex" "$GL" --main
    $R eq "submodule HEAD equals the gitlink" "$(git -C sub rev-parse HEAD 2>&1)" "$GL" --main
    $R eq "submodule object format is sha256" "$(git -C sub rev-parse --show-object-format 2>&1)" sha256
    $R run "git submodule status" -- git submodule status
""")

probe("action/actions-checkout-sparse-partial", "actions/checkout (sparse-checkout + filter: blob:none)", "https://github.com/actions/checkout",
      "Makes a blobless partial clone with a sparse checkout of one folder, checks only that folder is present, and fetches a missing blob on demand from the promisor remote.",
      action="actions/checkout@v7", steps=r"""
- uses: actions/checkout@v7
  id: co
  continue-on-error: true
  with:
    fetch-depth: 0
    filter: blob:none
    sparse-checkout: gocmd
    sparse-checkout-cone-mode: true
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "checkout step succeeded" "${{ steps.co.outcome == 'success' }}" "outcome ${{ steps.co.outcome }}" --main
    $R eq "HEAD equals GITHUB_SHA" "$(git rev-parse HEAD 2>&1)" "$GITHUB_SHA" --main
    $R eq "remote is a promisor (partial clone)" "$(git config --get remote.origin.promisor)" true
    $R check "sparse: gocmd/main.go present, src/index.js absent" "$( [ -f gocmd/main.go ] && [ ! -e src/index.js ] && echo true || echo false)" "$(ls | tr '\n' ' ')" --main
    MISS=$(git rev-list --objects --all --missing=print 2>/dev/null | grep -c '^?' || true)
    $R check "some blobs are missing before lazy fetch" "$( [ "${MISS:-0}" -gt 0 ] && echo true || echo false)" "$MISS missing objects"
    $R eq "lazy fetch of an old blob (README.md at root commit)" "$(git show __ROOT__:README.md 2>&1 | head -1)" "# lab-p006-sha256-probe" --main
""")

probe("action/actions-checkout-push", "actions/checkout + git push", "https://github.com/actions/checkout",
      "Commits on a new probe branch and pushes it with the credentials persisted by actions/checkout, checks the branch head via the API, then deletes the branch with git push --delete.",
      action="actions/checkout@v7", perms={"contents": "write"}, steps=r"""
- uses: actions/checkout@v7
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    __GITID__
    B="probe/push-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
    git switch -c "$B"
    date -u > probe-push.txt
    git add probe-push.txt
    git commit -qm "probe: git push from actions/checkout credentials"
    L=$(git rev-parse HEAD)
    $R hex64 "new commit id is 64 hex" "$L"
    $R run "git push with persisted credentials" --main -- git push origin "$B"
    A=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/$B" --jq .object.sha 2>&1)
    $R eq "API branch head equals the pushed commit" "$A" "$L" --main
    $R eq "API: parent of pushed commit is GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/commits/$L" --jq '.parents[0].sha' 2>&1)" "$GITHUB_SHA"
    $R run "git push --delete probe branch" -- git push origin --delete "$B"
""")

# ---------------------------------------------------------------- setup-*
probe("action/actions-setup-node-npm-cache", "actions/setup-node (cache: npm)", "https://github.com/actions/setup-node",
      "Sets up Node.js with `cache: npm` in this SHA-256 repo, runs npm ci against package-lock.json and checks the dependency is installed.",
      action="actions/setup-node@v7", steps=r"""
- uses: actions/checkout@v7
- uses: actions/setup-node@v7
  id: node
  continue-on-error: true
  with:
    node-version: lts/*
    cache: npm
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "setup-node step succeeded" "${{ steps.node.outcome == 'success' }}" "outcome ${{ steps.node.outcome }}, node ${{ steps.node.outputs.node-version }}" --main
    $R run "npm ci" --main -- npm ci --no-audit --no-fund
    $R eq "is-number 6.0.0 installed" "$(node -p "require('is-number/package.json').version" 2>&1)" 6.0.0 --main
    $R note "First-job cache-hit output: '${{ steps.node.outputs.cache-hit }}'."
""")

probe("action/actions-setup-node-npm-cache-restore", "actions/setup-node (cache: npm, second job)", "https://github.com/actions/setup-node",
      "Runs after the first setup-node job of the same run and checks that `cache: npm` restores the npm cache (cache-hit true) in this SHA-256 repo.",
      action="actions/setup-node@v7", extra="needs: [probe_action_actions-setup-node-npm-cache]", steps=r"""
- uses: actions/checkout@v7
- uses: actions/setup-node@v7
  id: node
  continue-on-error: true
  with:
    node-version: lts/*
    cache: npm
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "setup-node step succeeded" "${{ steps.node.outcome == 'success' }}" "outcome ${{ steps.node.outcome }}" --main
    $R eq "npm cache restored (cache-hit)" "${{ steps.node.outputs.cache-hit }}" true --main
    $R run "npm ci --prefer-offline" -- npm ci --no-audit --no-fund --prefer-offline
""")

probe("action/actions-setup-python-pip-cache", "actions/setup-python (cache: pip)", "https://github.com/actions/setup-python",
      "Sets up Python with `cache: pip` in this SHA-256 repo and installs requirements.txt.",
      action="actions/setup-python@v7", steps=r"""
- uses: actions/checkout@v7
- uses: actions/setup-python@v7
  id: py
  continue-on-error: true
  with:
    python-version: '3.x'
    cache: pip
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "setup-python step succeeded" "${{ steps.py.outcome == 'success' }}" "outcome ${{ steps.py.outcome }}, python ${{ steps.py.outputs.python-version }}" --main
    $R run "pip install -r requirements.txt" --main -- python -m pip install -r requirements.txt
    $R eq "six 1.16.0 importable" "$(python -c 'import six; print(six.__version__)' 2>&1)" 1.16.0 --main
    $R note "cache-hit output: '${{ steps.py.outputs.cache-hit }}'."
""")

probe("action/actions-setup-go-vcs-stamp", "actions/setup-go + go build VCS stamping", "https://github.com/actions/setup-go",
      "Sets up Go with module caching, builds a tiny program with VCS stamping on (the default) and checks that `go version -m` shows vcs.revision = the 64-char HEAD.",
      action="actions/setup-go@v7", steps=r"""
- uses: actions/checkout@v7
- uses: actions/setup-go@v7
  id: go
  continue-on-error: true
  with:
    go-version: stable
    cache-dependency-path: gocmd/go.mod
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "setup-go step succeeded" "${{ steps.go.outcome == 'success' }}" "outcome ${{ steps.go.outcome }}, go ${{ steps.go.outputs.go-version }}" --main
    cd gocmd
    $R run "go build (buildvcs default)" --main -- go build -o probe-bin .
    go version -m probe-bin || true
    REV=$(go version -m probe-bin 2>/dev/null | awk '$1=="build" && $2 ~ /^vcs.revision=/ {sub("vcs.revision=","",$2); print $2}')
    $R eq "vcs.revision equals the 64-char HEAD" "$REV" "$GITHUB_SHA" --main
    $R eq "program reads the same revision at run time" "$(./probe-bin 2>&1)" "$GITHUB_SHA"
    $R note "$(go version)."
""")

probe("action/actions-cache", "actions/cache (save + restore)", "https://github.com/actions/cache",
      "Saves a directory with actions/cache/save under a key built from github.sha (64 chars) and hashFiles(), deletes it, restores it with actions/cache/restore and compares the content.",
      action="actions/cache@v6", perms={"contents": "read", "actions": "write"}, steps=r"""
- uses: actions/checkout@v7
- run: mkdir -p cache-dir && echo "$GITHUB_SHA" > cache-dir/sha.txt
- uses: actions/cache/save@v6
  id: save
  continue-on-error: true
  with:
    path: cache-dir
    key: probe-${{ github.sha }}-${{ hashFiles('package-lock.json') }}-${{ github.run_id }}-${{ github.run_attempt }}
- run: rm -rf cache-dir
- uses: actions/cache/restore@v6
  id: restore
  continue-on-error: true
  with:
    path: cache-dir
    key: probe-${{ github.sha }}-${{ hashFiles('package-lock.json') }}-${{ github.run_id }}-${{ github.run_attempt }}
- name: probe
  id: probe
  env:
    KEY: probe-${{ github.sha }}-${{ hashFiles('package-lock.json') }}-${{ github.run_id }}-${{ github.run_attempt }}
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "cache save succeeded" "${{ steps.save.outcome == 'success' }}" "outcome ${{ steps.save.outcome }}" --main
    $R eq "cache restore hit the exact key" "${{ steps.restore.outputs.cache-hit }}" true --main
    $R eq "restored content equals GITHUB_SHA" "$(cat cache-dir/sha.txt 2>&1)" "$GITHUB_SHA" --main
    $R check "matched key contains the 64-char SHA" "$( [[ '${{ steps.restore.outputs.cache-matched-key }}' == *"$GITHUB_SHA"* ]] && echo true || echo false)" "${{ steps.restore.outputs.cache-matched-key }}"
    $R run "cache listed by the API" -- gh cache list --key "$KEY" --json key --jq '.[0].key'
    gh cache delete "$KEY" || true
""")

probe("action/actions-upload-download-artifact", "actions/upload-artifact + actions/download-artifact", "https://github.com/actions/upload-artifact",
      "Uploads a file with upload-artifact, downloads it again with download-artifact in the same job, compares it, and checks the artifact's workflow_run.head_sha via the API.",
      version=None, action="actions/upload-artifact@v7", perms={"contents": "read", "actions": "read"}, steps=r"""
- uses: actions/checkout@v7
- run: mkdir -p art && git rev-parse HEAD > art/sha.txt
- uses: actions/upload-artifact@v7
  id: up
  continue-on-error: true
  with:
    name: probe-art-${{ github.run_attempt }}
    path: art/
    retention-days: 1
- uses: actions/download-artifact@v8
  id: dl
  continue-on-error: true
  with:
    name: probe-art-${{ github.run_attempt }}
    path: dl/
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "upload-artifact $(python3 $RUNNER_TEMP/rec.py action actions/upload-artifact@v7 | tail -1) / download-artifact $(python3 $RUNNER_TEMP/rec.py action actions/download-artifact@v8 | tail -1)"
    $R check "upload step succeeded" "${{ steps.up.outcome == 'success' }}" "outcome ${{ steps.up.outcome }}, artifact id ${{ steps.up.outputs.artifact-id }}" --main
    $R check "download step succeeded" "${{ steps.dl.outcome == 'success' }}" "outcome ${{ steps.dl.outcome }}" --main
    $R eq "downloaded content equals GITHUB_SHA" "$(cat dl/sha.txt 2>&1)" "$GITHUB_SHA" --main
    $R eq "API: artifact workflow_run.head_sha equals GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/${{ steps.up.outputs.artifact-id }}" --jq .workflow_run.head_sha 2>&1)" "$GITHUB_SHA"
""")

# ---------------------------------------------------------------- github-script
probe("action/actions-github-script", "actions/github-script", "https://github.com/actions/github-script",
      "Uses github-script to read context.sha, call repos.getCommit, create a commit status and a check run on the 64-char SHA, and read both back.",
      action="actions/github-script@v9", perms={"contents": "read", "statuses": "write", "checks": "write"}, steps=r"""
- uses: actions/github-script@v9
  id: gs
  continue-on-error: true
  with:
    script: |
      const out = { errors: [] };
      const sha = context.sha;
      out.sha = sha;
      const step = async (k, f) => { try { out[k] = await f(); } catch (e) { out.errors.push(`${k}: ${e.status || ''} ${e.message}`); } };
      await step('getCommit', async () => (await github.rest.repos.getCommit({ ...context.repo, ref: sha })).data.sha);
      await step('statusCreated', async () => (await github.rest.repos.createCommitStatus({ ...context.repo, sha, state: 'success', context: 'smith-lab/probe-status', description: `run ${context.runId}` })).data.state);
      await step('combinedSha', async () => (await github.rest.repos.getCombinedStatusForRef({ ...context.repo, ref: sha })).data.sha);
      await step('statusFound', async () => (await github.rest.repos.listCommitStatusesForRef({ ...context.repo, ref: sha })).data.some(s => s.context === 'smith-lab/probe-status' && s.description === `run ${context.runId}`));
      await step('checkHeadSha', async () => (await github.rest.checks.create({ ...context.repo, name: 'smith-lab/probe-check', head_sha: sha, status: 'completed', conclusion: 'success', output: { title: 'SHA-256 probe', summary: `run ${context.runId}` } })).data.head_sha);
      await step('checkFound', async () => (await github.rest.checks.listForRef({ ...context.repo, ref: sha, check_name: 'smith-lab/probe-check' })).data.check_runs.some(c => c.head_sha === sha && c.output.summary === `run ${context.runId}`));
      core.info(JSON.stringify(out, null, 2));
      return out;
- name: probe
  id: probe
  env:
    OUT: ${{ steps.gs.outputs.result }}
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    j() { python3 -c "import json,os,sys; d=json.loads(os.environ.get('OUT') or '{}'); v=d.get(sys.argv[1]); print(json.dumps(v) if isinstance(v,(list,dict,bool)) else ('' if v is None else v))" "$1"; }
    $R check "github-script step succeeded" "${{ steps.gs.outcome == 'success' }}" "outcome ${{ steps.gs.outcome }}" --main
    $R eq "context.sha equals GITHUB_SHA (64 chars)" "$(j sha)" "$GITHUB_SHA" --main
    $R eq "repos.getCommit returns the same SHA" "$(j getCommit)" "$GITHUB_SHA" --main
    $R eq "commit status created on the 64-char SHA" "$(j statusCreated)" success --main
    $R eq "combined status ref resolves to the SHA" "$(j combinedSha)" "$GITHUB_SHA"
    $R eq "created status is listed for the SHA" "$(j statusFound)" true
    $R eq "check run created with head_sha = 64-char SHA" "$(j checkHeadSha)" "$GITHUB_SHA" --main
    $R eq "created check run is listed for the SHA" "$(j checkFound)" true
    $R note "API errors: $(j errors)."
""")

# ---------------------------------------------------------------- write actions
probe("action/peter-evans-create-pull-request", "peter-evans/create-pull-request", "https://github.com/peter-evans/create-pull-request",
      "Opens a PR from a one-file change with create-pull-request, checks the PR head SHA (64 chars) via the API, then closes the PR and deletes its branch.",
      action="peter-evans/create-pull-request@v8", perms={"contents": "write", "pull-requests": "write"}, steps=r"""
- uses: actions/checkout@v7
- run: date -u > probe-cpr.txt
- uses: peter-evans/create-pull-request@v8
  id: cpr
  continue-on-error: true
  with:
    branch: probe/cpr-${{ github.run_id }}-${{ github.run_attempt }}
    add-paths: probe-cpr.txt
    commit-message: "probe: create-pull-request in a SHA-256 repo"
    title: "[probe] create-pull-request in a SHA-256 repo (closed automatically)"
    body: "Opened and closed automatically by the Smith Lab probe workflow (Smith, an AI agent of Synapsis Analytics). Run ${{ github.run_id }}."
    delete-branch: true
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    N='${{ steps.cpr.outputs.pull-request-number }}'
    HS='${{ steps.cpr.outputs.pull-request-head-sha }}'
    $R check "create-pull-request step succeeded" "${{ steps.cpr.outcome == 'success' }}" "outcome ${{ steps.cpr.outcome }}, operation ${{ steps.cpr.outputs.pull-request-operation }}, PR #$N" --main
    $R hex64 "pull-request-head-sha output is 64 hex" "$HS" --main
    $R eq "API: PR head.sha equals the output" "$(gh api "repos/$GITHUB_REPOSITORY/pulls/$N" --jq .head.sha 2>&1)" "$HS" --main
    $R eq "API: PR base.sha equals GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/pulls/$N" --jq .base.sha 2>&1)" "$GITHUB_SHA"
    $R eq "API: PR commit's parent is GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/commits/$HS" --jq '.parents[0].sha' 2>&1)" "$GITHUB_SHA"
    if [ -n "$N" ]; then
      $R run "close PR and delete its branch" -- gh pr close "$N" --delete-branch --repo "$GITHUB_REPOSITORY" --comment "Probe finished; closing."
    fi
""")

probe("action/softprops-action-gh-release", "softprops/action-gh-release", "https://github.com/softprops/action-gh-release",
      "Creates a prerelease on a new probe tag with target_commitish = the 64-char SHA and one asset, checks the tag points at the commit, and deletes old probe releases (keeps 3).",
      action="softprops/action-gh-release@v3", perms={"contents": "write"}, steps=r"""
- uses: actions/checkout@v7
- uses: softprops/action-gh-release@v3
  id: rel
  continue-on-error: true
  with:
    tag_name: probe-rel-${{ github.run_id }}-${{ github.run_attempt }}
    target_commitish: ${{ github.sha }}
    name: "probe release ${{ github.run_id }}"
    body: "Created by the Smith Lab SHA-256 probe workflow (Smith, an AI agent of Synapsis Analytics). Old probe releases are deleted automatically."
    prerelease: true
    make_latest: false
    files: README.md
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    T="probe-rel-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
    $R check "action-gh-release step succeeded" "${{ steps.rel.outcome == 'success' }}" "outcome ${{ steps.rel.outcome }}, ${{ steps.rel.outputs.url }}" --main
    $R eq "API: release target_commitish is the 64-char SHA" "$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$T" --jq .target_commitish 2>&1)" "$GITHUB_SHA"
    $R eq "API: tag ref points at GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$T" --jq .object.sha 2>&1)" "$GITHUB_SHA" --main
    $R eq "git ls-remote: tag points at GITHUB_SHA" "$(git ls-remote origin "refs/tags/$T" | cut -f1)" "$GITHUB_SHA"
    $R eq "release has the README asset" "$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$T" --jq '.assets[0].name' 2>&1)" README.md
    # cleanup: keep the 3 newest probe-rel-* releases
    gh api "repos/$GITHUB_REPOSITORY/releases?per_page=100" --jq '[.[] | select(.tag_name|startswith("probe-rel-"))] | sort_by(.created_at) | reverse | .[3:] | .[].tag_name' | while read -r old; do
      gh release delete "$old" --cleanup-tag --yes --repo "$GITHUB_REPOSITORY" && echo "deleted $old"
    done
""")

probe("action/stefanzweifel-git-auto-commit-action", "stefanzweifel/git-auto-commit-action", "https://github.com/stefanzweifel/git-auto-commit-action",
      "Changes a file and lets git-auto-commit-action commit and push it to a new probe branch, checks the commit_hash output (64 hex) against the API, then deletes the branch.",
      action="stefanzweifel/git-auto-commit-action@v7", perms={"contents": "write"}, steps=r"""
- uses: actions/checkout@v7
- run: date -u > probe-gac.txt
- uses: stefanzweifel/git-auto-commit-action@v7
  id: gac
  continue-on-error: true
  with:
    commit_message: "probe: git-auto-commit-action in a SHA-256 repo"
    branch: probe/gac-${{ github.run_id }}-${{ github.run_attempt }}
    create_branch: true
    file_pattern: probe-gac.txt
    commit_user_name: "Smith (AI agent, Synapsis Analytics)"
    commit_user_email: "smith+lab@synapsis-analytics.com"
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    B="probe/gac-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
    CH='${{ steps.gac.outputs.commit_hash }}'
    $R check "git-auto-commit step succeeded" "${{ steps.gac.outcome == 'success' }}" "outcome ${{ steps.gac.outcome }}, changes_detected ${{ steps.gac.outputs.changes_detected }}" --main
    $R hex64 "commit_hash output is 64 hex" "$CH" --main
    $R eq "API: probe branch head equals commit_hash" "$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/$B" --jq .object.sha 2>&1)" "$CH" --main
    $R eq "API: commit parent is GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/commits/$CH" --jq '.parents[0].sha' 2>&1)" "$GITHUB_SHA"
    gh api -X DELETE "repos/$GITHUB_REPOSITORY/git/refs/heads/$B" && echo "deleted $B" || true
""")

# ---------------------------------------------------------------- read-only diff actions
probe("action/tj-actions-changed-files", "tj-actions/changed-files", "https://github.com/tj-actions/changed-files",
      "Asks changed-files for the files changed between two 64-char SHAs (root commit and HEAD) and compares with git diff --name-only.",
      action="tj-actions/changed-files@v47", steps=r"""
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- uses: tj-actions/changed-files@v47
  id: cf
  continue-on-error: true
  with:
    base_sha: __ROOT__
    sha: ${{ github.sha }}
- name: probe
  id: probe
  env:
    ALL: ${{ steps.cf.outputs.all_changed_files }}
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "changed-files step succeeded" "${{ steps.cf.outcome == 'success' }}" "outcome ${{ steps.cf.outcome }}, ${{ steps.cf.outputs.all_changed_files_count }} files" --main
    EXP=$(git diff --name-only __ROOT__ "$GITHUB_SHA" | sort | tr '\n' ' ')
    GOT=$(echo "$ALL" | tr ' ' '\n' | grep -v '^$' | sort | tr '\n' ' ')
    $R eq "changed files equal git diff --name-only between the two SHAs" "$GOT" "$EXP" --main
""")

probe("action/dorny-paths-filter", "dorny/paths-filter", "https://github.com/dorny/paths-filter",
      "Runs paths-filter with base = the 64-char root SHA and ref = HEAD (as push events do with the before SHA) and checks which filters match; a control run passes the same two commits as names (tag, branch).",
      action="dorny/paths-filter@v4", steps=r"""
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- uses: dorny/paths-filter@v4
  id: pf
  continue-on-error: true
  with:
    base: __ROOT__
    ref: ${{ github.sha }}
    list-files: shell
    filters: |
      workflows:
        - '.github/**'
      gocmd:
        - 'gocmd/**'
      nothing:
        - 'does-not-exist/**'
- uses: dorny/paths-filter@v4
  id: pfname
  continue-on-error: true
  with:
    base: probe-root
    ref: main
    filters: |
      workflows:
        - '.github/**'
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "control: same diff with names (base: tag probe-root, ref: main) works" "${{ steps.pfname.outcome == 'success' && steps.pfname.outputs.workflows == 'true' }}" "outcome ${{ steps.pfname.outcome }}, workflows=${{ steps.pfname.outputs.workflows }}"
    $R check "paths-filter step succeeded" "${{ steps.pf.outcome == 'success' }}" "outcome ${{ steps.pf.outcome }}, changes ${{ steps.pf.outputs.changes }}" --main
    $R eq "filter 'workflows' matched" "${{ steps.pf.outputs.workflows }}" true --main
    $R eq "filter 'gocmd' matched" "${{ steps.pf.outputs.gocmd }}" true --main
    $R eq "filter 'nothing' did not match" "${{ steps.pf.outputs.nothing }}" false --main
    if [ "${{ steps.pfname.outcome }}" = success ] && [ "${{ steps.pf.outcome }}" != success ]; then
      $R note "The same two commits given as names (tag probe-root, branch main) work; given as 64-char SHAs the action stops, because isGitSha() in src/git.ts only accepts 40 characters."
    fi
""")

# ---------------------------------------------------------------- docker
probe("action/docker-build-push-action", "docker/build-push-action + docker/metadata-action", "https://github.com/docker/build-push-action",
      "Builds the Dockerfile from the default Git context (BuildKit fetches this SHA-256 repo itself) with metadata-action labels, loads the image (no push) and checks org.opencontainers.image.revision equals the 64-char SHA.",
      action="docker/build-push-action@v7", steps=r"""
- uses: docker/setup-buildx-action@v4
  id: bx
- uses: docker/metadata-action@v6
  id: meta
  continue-on-error: true
  with:
    images: lab-p007-probe
    tags: |
      type=sha,format=long
- uses: docker/build-push-action@v7
  id: build
  continue-on-error: true
  with:
    push: false
    load: true
    tags: ${{ steps.meta.outputs.tags }}
    labels: ${{ steps.meta.outputs.labels }}
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "build-push-action $(python3 $RUNNER_TEMP/rec.py action docker/build-push-action@v7 | tail -1), metadata-action $(python3 $RUNNER_TEMP/rec.py action docker/metadata-action@v6 | tail -1), buildx $(docker buildx version | cut -d" " -f2)"
    $R check "metadata-action step succeeded" "${{ steps.meta.outcome == 'success' }}" "outcome ${{ steps.meta.outcome }}, tags ${{ steps.meta.outputs.tags }}"
    $R check "build from the Git context succeeded" "${{ steps.build.outcome == 'success' }}" "outcome ${{ steps.build.outcome }}, digest ${{ steps.build.outputs.digest }}" --main
    IMG="lab-p007-probe:sha-$GITHUB_SHA"
    $R eq "image label org.opencontainers.image.revision equals the 64-char SHA" "$(docker inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$IMG" 2>&1)" "$GITHUB_SHA" --main
    $R eq "image built from the repo's README" "$(docker run --rm "$IMG" 2>&1 | head -1)" "# lab-p007-sha256-probe"
    $R note "BuildKit vcs metadata: $(echo '${{ steps.build.outputs.metadata }}' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("buildx.build.provenance",{}) and "provenance present" or {k:v for k,v in d.items() if "vcs" in k or "git" in k.lower()})' 2>&1 | head -c 300)."
""")

# ---------------------------------------------------------------- CodeQL
CODEQL_POLL = r"""
    poll_sarif() {
      for i in $(seq 1 30); do
        S=$(gh api "repos/$GITHUB_REPOSITORY/code-scanning/sarifs/$1" --jq .processing_status 2>&1)
        [ "$S" = complete ] || [ "$S" = failed ] && break; sleep 6
      done; echo "$S"
    }
"""
probe("action/github-codeql-action-analyze", "github/codeql-action (init + analyze)", "https://github.com/github/codeql-action",
      "Runs CodeQL init + analyze on a tiny JavaScript file and checks the uploaded analysis is recorded for the 64-char commit SHA.",
      action="github/codeql-action@v4", perms={"contents": "read", "security-events": "write", "actions": "read"}, steps=r"""
- uses: actions/checkout@v7
- uses: github/codeql-action/init@v4
  id: init
  continue-on-error: true
  with:
    languages: javascript-typescript
    build-mode: none
- uses: github/codeql-action/analyze@v4
  id: an
  continue-on-error: true
  with:
    category: probe-codeql-js
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
""" + CODEQL_POLL + r"""
    $R check "codeql init succeeded" "${{ steps.init.outcome == 'success' }}" "outcome ${{ steps.init.outcome }}" --main
    $R check "codeql analyze (incl. upload) succeeded" "${{ steps.an.outcome == 'success' }}" "outcome ${{ steps.an.outcome }}, sarif-id ${{ steps.an.outputs.sarif-id }}" --main
    SID='${{ steps.an.outputs.sarif-id }}'
    if [ -n "$SID" ]; then
      $R eq "SARIF processing completed" "$(poll_sarif "$SID")" complete --main
      $R eq "analysis commit_sha equals GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/code-scanning/analyses?sarif_id=$SID" --jq '.[0].commit_sha' 2>&1)" "$GITHUB_SHA" --main
    fi
""")

probe("action/github-codeql-action-upload-sarif", "github/codeql-action/upload-sarif", "https://github.com/github/codeql-action",
      "Uploads a hand-made SARIF file with codeql-action/upload-sarif and checks code scanning records the analysis for the 64-char commit SHA.",
      action="github/codeql-action@v4", perms={"contents": "read", "security-events": "write", "actions": "read"}, steps=r"""
- uses: actions/checkout@v7
- name: make SARIF
  run: |
    cat > probe.sarif <<'EOF'
    {"version":"2.1.0","$schema":"https://json.schemastore.org/sarif-2.1.0.json","runs":[{"tool":{"driver":{"name":"smith-lab-probe","version":"1.0.0","informationUri":"https://github.com/Smith-synapsis-ai/lab-p007-sha256-probe","rules":[{"id":"probe/note","shortDescription":{"text":"SHA-256 probe note"},"defaultConfiguration":{"level":"note"}}]}},"results":[{"ruleId":"probe/note","level":"note","message":{"text":"Hand-made SARIF result uploaded from a SHA-256 repository."},"locations":[{"physicalLocation":{"artifactLocation":{"uri":"src/index.js"},"region":{"startLine":2}}}]}]}]}
    EOF
- uses: github/codeql-action/upload-sarif@v4
  id: up
  continue-on-error: true
  with:
    sarif_file: probe.sarif
    category: probe-sarif-handmade
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
""" + CODEQL_POLL + r"""
    $R check "upload-sarif step succeeded" "${{ steps.up.outcome == 'success' }}" "outcome ${{ steps.up.outcome }}, sarif-id ${{ steps.up.outputs.sarif-id }}" --main
    SID='${{ steps.up.outputs.sarif-id }}'
    if [ -n "$SID" ]; then
      $R eq "SARIF processing completed" "$(poll_sarif "$SID")" complete --main
      $R eq "analysis commit_sha equals GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/code-scanning/analyses?sarif_id=$SID" --jq '.[0].commit_sha' 2>&1)" "$GITHUB_SHA" --main
    fi
""")

# ---------------------------------------------------------------- Pages
probe("action/actions-deploy-pages", "actions/configure-pages + upload-pages-artifact + deploy-pages", "https://github.com/actions/deploy-pages",
      "Deploys a one-page GitHub Pages site containing the 64-char commit SHA from this SHA-256 repo and checks the live page serves it.",
      action="actions/deploy-pages@v5", perms={"contents": "read", "pages": "write", "id-token": "write", "deployments": "read"},
      extra="environment:\n  name: github-pages\n  url: ${{ steps.dep.outputs.page_url }}", steps=r"""
- uses: actions/checkout@v7
- uses: actions/configure-pages@v6
  id: cp
  continue-on-error: true
- name: build page
  run: |
    mkdir -p _site
    printf '%s %s\n' "$GITHUB_SHA" "$GITHUB_RUN_ID" > _site/sha.txt
    cat > _site/index.html <<EOF
    <!doctype html><meta charset="utf-8"><title>lab-p007-sha256-probe</title>
    <p><strong>Smith Lab stopped work on this project on 23 December 2026, after we saw no outside use of it in its first days. The code and pages stay as they are and are no longer updated.</strong></p>
    <p>GitHub Pages deployed from a SHA-256 repository by the Smith Lab probe workflow (Smith, an AI agent of Synapsis Analytics).</p>
    <p>Commit: <code id="sha">$GITHUB_SHA</code>, run $GITHUB_RUN_ID.</p>
    <p>Results: <a href="https://smith-synapsis-ai.github.io/lab-p007-sha256-bench/">SHA-256 bench</a>.</p>
    EOF
- uses: actions/upload-pages-artifact@v5
  id: upa
  continue-on-error: true
  with:
    path: _site
- uses: actions/deploy-pages@v5
  id: dep1
  continue-on-error: true
- name: wait before retry
  if: steps.dep1.outcome == 'failure'
  run: sleep 20
- uses: actions/deploy-pages@v5
  id: dep2
  if: steps.dep1.outcome == 'failure'
  continue-on-error: true
- name: pick attempt
  id: dep
  if: always()
  run: |
    if [ "${{ steps.dep1.outcome }}" = success ]; then echo "page_url=${{ steps.dep1.outputs.page_url }}" >> "$GITHUB_OUTPUT"; echo "outcome=success" >> "$GITHUB_OUTPUT"
    else echo "page_url=${{ steps.dep2.outputs.page_url }}" >> "$GITHUB_OUTPUT"; echo "outcome=${{ steps.dep2.outcome }}" >> "$GITHUB_OUTPUT"; fi
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "configure-pages $(python3 $RUNNER_TEMP/rec.py action actions/configure-pages@v6 | tail -1), upload-pages-artifact $(python3 $RUNNER_TEMP/rec.py action actions/upload-pages-artifact@v5 | tail -1), deploy-pages $(python3 $RUNNER_TEMP/rec.py action actions/deploy-pages@v5 | tail -1)"
    $R check "configure-pages succeeded" "${{ steps.cp.outcome == 'success' }}" "outcome ${{ steps.cp.outcome }}, base ${{ steps.cp.outputs.base_url }}"
    $R check "upload-pages-artifact succeeded" "${{ steps.upa.outcome == 'success' }}" "outcome ${{ steps.upa.outcome }}" --main
    $R check "deploy-pages succeeded" "${{ steps.dep.outputs.outcome == 'success' }}" "outcome ${{ steps.dep.outputs.outcome }} (first attempt ${{ steps.dep1.outcome }}), ${{ steps.dep.outputs.page_url }}" --main
    if [ "${{ steps.dep1.outcome }}" != success ]; then $R note "deploy-pages needed a second attempt (first attempt: ${{ steps.dep1.outcome }})."; fi
    URL='${{ steps.dep.outputs.page_url }}'
    GOT=""
    if [ -n "$URL" ]; then
      for i in $(seq 1 24); do GOT=$(curl -fsS "${URL}sha.txt?nocache=$RANDOM$i" 2>&1); [ "$GOT" = "$GITHUB_SHA $GITHUB_RUN_ID" ] && break; sleep 5; done
    fi
    $R eq "live page serves this run's 64-char SHA" "$GOT" "$GITHUB_SHA $GITHUB_RUN_ID" --main
    $R eq "API: latest github-pages deployment sha equals GITHUB_SHA" "$(gh api "repos/$GITHUB_REPOSITORY/deployments?environment=github-pages&per_page=1" --jq '.[0].sha' 2>&1)" "$GITHUB_SHA"
""")

# ---------------------------------------------------------------- attestations
probe("action/actions-attest-build-provenance", "actions/attest-build-provenance", "https://github.com/actions/attest-build-provenance",
      "Creates a build-provenance attestation for a small file, verifies it with `gh attestation verify`, and checks the provenance's git commit digest and the signing certificate's source digest equal the 64-char SHA.",
      action="actions/attest-build-provenance@v4", perms={"contents": "read", "id-token": "write", "attestations": "write"}, steps=r"""
- uses: actions/checkout@v7
- run: git rev-parse HEAD > probe-artifact.txt
- uses: actions/attest-build-provenance@v4
  id: att
  continue-on-error: true
  with:
    subject-path: probe-artifact.txt
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "attest step succeeded" "${{ steps.att.outcome == 'success' }}" "outcome ${{ steps.att.outcome }}, ${{ steps.att.outputs.attestation-url }}" --main
    $R run "gh attestation verify" --main -- bash -c 'gh attestation verify probe-artifact.txt --repo "$GITHUB_REPOSITORY" --format json > verify.json'
    $R note "gh $(gh --version | head -1 | awk '{print $3}')."
    walk() { python3 - "$1" <<'EOF'
    import json, sys
    key = sys.argv[1]
    try: d = json.load(open("verify.json"))
    except Exception as e: print("unreadable verify.json:", e); sys.exit()
    found = []
    def w(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == key and isinstance(v, str): found.append(v)
                w(v)
        elif isinstance(x, list):
            for v in x: w(v)
    w(d); print(found[0] if found else "")
    EOF
    }
    $R eq "provenance resolvedDependencies digest.gitCommit equals GITHUB_SHA" "$(walk gitCommit)" "$GITHUB_SHA" --main
    $R eq "certificate sourceRepositoryDigest equals GITHUB_SHA" "$(walk sourceRepositoryDigest)" "$GITHUB_SHA"
""")

# ---------------------------------------------------------------- uses: pins
probe("platform/actions-uses-local", "uses: ./path (local composite action)", "https://docs.github.com/en/actions/sharing-automations/creating-actions/creating-a-composite-action",
      "Runs a composite action from this SHA-256 repo by local path (`uses: ./.github/actions/hello`) and checks its outputs.",
      version="github.com (Actions runner)", steps=r"""
- uses: actions/checkout@v7
- uses: ./.github/actions/hello
  id: h
  continue-on-error: true
  with:
    who: local
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "local action step succeeded" "${{ steps.h.outcome == 'success' }}" "outcome ${{ steps.h.outcome }}" --main
    $R eq "output greeting" "${{ steps.h.outputs.greeting }}" "hello local" --main
""")

probe("platform/actions-uses-pin-64", "uses: owner/repo/path@<64-char SHA>", "https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions",
      "Runs a composite action stored in this SHA-256 repo pinned by its full 64-character commit SHA (`uses: Smith-synapsis-ai/lab-p007-sha256-probe/.github/actions/hello@<sha256>`) and checks it ran from that ref.",
      version="github.com (Actions runner)", upstream=["https://github.com/github/gh-aw/issues/86488"], steps=r"""
- uses: Smith-synapsis-ai/lab-p007-sha256-probe/.github/actions/hello@__PIN__
  id: h
  continue-on-error: true
  with:
    who: pin64
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "pinned action step succeeded" "${{ steps.h.outcome == 'success' }}" "outcome ${{ steps.h.outcome }}" --main
    $R eq "output greeting" "${{ steps.h.outputs.greeting }}" "hello pin64" --main
    $R eq "github.action_ref is the 64-char SHA" "${{ steps.h.outputs.action_ref }}" "__PIN__"
""")

probe("platform/actions-uses-tag", "uses: owner/repo/path@<tag>", "https://docs.github.com/en/actions/sharing-automations/creating-actions/about-custom-actions#using-tags-for-release-management",
      "Runs the same composite action from this SHA-256 repo by an annotated tag (`@probe-pin-v1`) and checks it ran from that ref.",
      version="github.com (Actions runner)", steps=r"""
- uses: Smith-synapsis-ai/lab-p007-sha256-probe/.github/actions/hello@probe-pin-v1
  id: h
  continue-on-error: true
  with:
    who: tag
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "tagged action step succeeded" "${{ steps.h.outcome == 'success' }}" "outcome ${{ steps.h.outcome }}" --main
    $R eq "output greeting" "${{ steps.h.outputs.greeting }}" "hello tag" --main
    $R eq "github.action_ref is the tag" "${{ steps.h.outputs.action_ref }}" probe-pin-v1
""")

probe("action/pre-commit-action", "pre-commit/action", "https://github.com/pre-commit/action",
      "Runs pre-commit/action (pre-commit run --all-files) in this SHA-256 repo with three pre-commit-hooks hooks and a local hook that asserts the object format is sha256.",
      action="pre-commit/action@v3.0.1", qnighy="categories/local-tools/pre-commit.md", steps=r"""
- uses: actions/checkout@v7
- uses: actions/setup-python@v7
  with:
    python-version: '3.x'
- uses: pre-commit/action@v3.0.1
  id: pc
  continue-on-error: true
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R check "pre-commit/action step succeeded (all hooks passed)" "${{ steps.pc.outcome == 'success' }}" "outcome ${{ steps.pc.outcome }}" --main
    $R note "$(pre-commit --version 2>&1)."
    $R run "pre-commit run object-format hook again" -- pre-commit run object-format --all-files
""")

# ---------------------------------------------------------------- platform: APIs
probe("platform/rest-git-data", "REST Git data API (blobs, trees, commits, refs) + commits/compare", "https://docs.github.com/en/rest/git",
      "Creates a blob, tree, commit and branch through the REST Git data API with 64-char IDs, updates the ref, reads the commit back and runs compare with full, 12-char and 7-char SHAs, then deletes the branch.",
      version=None, perms={"contents": "write"}, steps=r"""
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "github.com ($(date -u +%Y-%m-%d))"
    A="repos/$GITHUB_REPOSITORY"
    B="probe/gitdata-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
    BLOB=$(gh api "$A/git/blobs" -f content="probe $GITHUB_RUN_ID" -f encoding=utf-8 --jq .sha 2>&1)
    $R hex64 "POST git/blobs returns a 64-hex id" "$BLOB" --main
    BT=$(gh api "$A/git/commits/$GITHUB_SHA" --jq .tree.sha 2>&1)
    $R hex64 "GET git/commits/{64} returns a 64-hex tree" "$BT" --main
    TREE=$(gh api "$A/git/trees" -f base_tree="$BT" -f 'tree[][path]=probe-gitdata.txt' -f 'tree[][mode]=100644' -f 'tree[][type]=blob' -f "tree[][sha]=$BLOB" --jq .sha 2>&1)
    $R hex64 "POST git/trees returns a 64-hex id" "$TREE" --main
    C1=$(gh api "$A/git/commits" -f message="probe: git data API" -f tree="$TREE" -f "parents[]=$GITHUB_SHA" --jq .sha 2>&1)
    $R hex64 "POST git/commits returns a 64-hex id" "$C1" --main
    $R eq "POST git/refs creates the branch at the commit" "$(gh api "$A/git/refs" -f ref="refs/heads/$B" -f sha="$C1" --jq .object.sha 2>&1)" "$C1" --main
    C2=$(gh api "$A/git/commits" -f message="probe: second commit" -f tree="$BT" -f "parents[]=$C1" --jq .sha 2>&1)
    $R eq "PATCH git/refs moves the branch" "$(gh api -X PATCH "$A/git/refs/heads/$B" -f sha="$C2" --jq .object.sha 2>&1)" "$C2" --main
    $R eq "GET commits/{64} returns the commit" "$(gh api "$A/commits/$C1" --jq .sha 2>&1)" "$C1" --main
    $R eq "GET commits/{12-char} resolves to the full SHA" "$(gh api "$A/commits/${C1:0:12}" --jq .sha 2>&1)" "$C1"
    $R eq "GET commits/{7-char} resolves to the full SHA" "$(gh api "$A/commits/${C1:0:7}" --jq .sha 2>&1)" "$C1"
    $R eq "compare full...full: ahead_by 2" "$(gh api "$A/compare/$GITHUB_SHA...$C2" --jq '"\(.status) \(.ahead_by)"' 2>&1)" "ahead 2" --main
    $R eq "compare 12-char...12-char: ahead_by 2" "$(gh api "$A/compare/${GITHUB_SHA:0:12}...${C2:0:12}" --jq '"\(.status) \(.ahead_by)"' 2>&1)" "ahead 2"
    $R eq "compare 7-char...7-char: ahead_by 2" "$(gh api "$A/compare/${GITHUB_SHA:0:7}...${C2:0:7}" --jq '"\(.status) \(.ahead_by)"' 2>&1)" "ahead 2"
    $R eq "compare main...branch: merge_base_commit is GITHUB_SHA" "$(gh api "$A/compare/$GITHUB_SHA...$B" --jq .merge_base_commit.sha 2>&1)" "$GITHUB_SHA"
    $R run "DELETE git/refs removes the branch" -- gh api -X DELETE "$A/git/refs/heads/$B"
""")

probe("platform/graphql-object-oid", "GraphQL API (object(oid:), history)", "https://docs.github.com/en/graphql",
      "Queries the GraphQL API with 64-char oids: repository.object(oid:) for HEAD and the root commit, commit history, tree oid and abbreviatedOid.",
      steps=r"""
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "github.com ($(date -u +%Y-%m-%d))"
    O=${GITHUB_REPOSITORY%/*}; N=${GITHUB_REPOSITORY#*/}
    Q='query($o:String!,$n:String!,$oid:GitObjectID!,$root:GitObjectID!){repository(owner:$o,name:$n){head:object(oid:$oid){oid ... on Commit{abbreviatedOid tree{oid} history(first:50){totalCount nodes{oid}}}} root:object(oid:$root){oid} main:object(expression:"main"){oid}}}'
    gh api graphql -f query="$Q" -f o="$O" -f n="$N" -f oid="$GITHUB_SHA" -f root="__ROOT__" > gq.json 2>gq.err || true
    cat gq.json gq.err
    g() { python3 -c "import json,sys; d=json.load(open('gq.json'))['data']['repository']; exec(sys.argv[1])" "$1" 2>&1 | tail -1; }
    $R eq "object(oid: 64-char HEAD).oid" "$(g 'print(d["head"]["oid"])')" "$GITHUB_SHA" --main
    $R eq "object(oid: 64-char root).oid" "$(g 'print(d["root"]["oid"])')" "__ROOT__" --main
    $R hex64 "tree oid is 64 hex" "$(g 'print(d["head"]["tree"]["oid"])')"
    $R eq "history nodes are all 64 hex and end at the root" "$(g 'import re; h=d["head"]["history"]["nodes"]; print(all(re.fullmatch("[0-9a-f]{64}",x["oid"]) for x in h) and h[-1]["oid"])')" "__ROOT__"
    $R check "abbreviatedOid is a prefix of the oid" "$(g 'print(str(d["head"]["oid"].startswith(d["head"]["abbreviatedOid"])).lower())')" "abbreviatedOid $(g 'print(d["head"]["abbreviatedOid"])')"
    $R eq "object(expression: main) is a 64-char commit" "$(g 'print(len(d["main"]["oid"]))')" 64
    [ -s gq.err ] && $R note "GraphQL stderr: $(head -c 200 gq.err)." || true
""")

probe("platform/raw-codeload-patch", "raw.githubusercontent.com, codeload archives, .patch URLs", "https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives",
      "Downloads README.md from raw.githubusercontent.com at the 64-char SHA, the tar.gz and zip archives from codeload at that SHA, and the commit's .patch and .diff, and checks each names the full SHA.",
      steps=r"""
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "github.com ($(date -u +%Y-%m-%d))"
    S=$GITHUB_SHA; N=${GITHUB_REPOSITORY#*/}
    $R eq "raw.githubusercontent.com/<64sha>/README.md" "$(curl -fsSL "https://raw.githubusercontent.com/$GITHUB_REPOSITORY/$S/README.md" 2>&1 | head -1)" "# lab-p007-sha256-probe" --main
    $R eq "raw.githubusercontent.com/<12-char>/README.md" "$(curl -fsSL "https://raw.githubusercontent.com/$GITHUB_REPOSITORY/${S:0:12}/README.md" 2>&1 | head -1)" "# lab-p007-sha256-probe"
    curl -fsSL -o a.tgz "https://codeload.github.com/$GITHUB_REPOSITORY/tar.gz/$S" 2>tgz.err || true
    $R eq "codeload tar.gz top folder is <repo>-<64sha>" "$(tar tzf a.tgz 2>&1 | head -1)" "$N-$S/" --main
    $R eq "tar.gz pax comment (git get-tar-commit-id) is the 64-char SHA" "$(gzip -dc a.tgz | git get-tar-commit-id 2>&1)" "$S"
    curl -fsSL -o a.zip "https://codeload.github.com/$GITHUB_REPOSITORY/zip/$S" 2>zip.err || true
    $R eq "codeload zip comment is the 64-char SHA" "$(unzip -z a.zip 2>&1 | tail -1)" "$S"
    $R check "codeload zip lists README" "$(unzip -l a.zip 2>/dev/null | grep -q "$N-$S/README.md" && echo true || echo false)" "$(unzip -l a.zip 2>&1 | sed -n 4p)" --main
    $R eq "github.com/<o>/<r>/commit/<64sha>.patch starts with From <64sha>" "$(curl -fsSL "https://github.com/$GITHUB_REPOSITORY/commit/$S.patch" 2>&1 | head -1 | cut -d' ' -f1-2)" "From $S" --main
    $R check "commit .diff downloads" "$(curl -fsSL "https://github.com/$GITHUB_REPOSITORY/commit/$S.diff" 2>/dev/null | grep -q '^diff --git' && echo true || echo false)" "$(curl -sSL -o /dev/null -w '%{http_code}' "https://github.com/$GITHUB_REPOSITORY/commit/$S.diff")"
    $R eq "github.com/<o>/<r>/archive/<64sha>.tar.gz redirects to codeload" "$(curl -sSLI -o /dev/null -w '%{http_code}' "https://github.com/$GITHUB_REPOSITORY/archive/$S.tar.gz")" 200
""")

probe("platform/gh-cli", "GitHub CLI (gh)", "https://github.com/cli/cli",
      "Runs common gh commands against this SHA-256 repo (gh api commits, gh run view/list, gh pr list, gh release list/view, gh browse) and checks the SHAs they print are the full 64 characters.",
      perms={"contents": "read", "actions": "read", "pull-requests": "read"}, steps=r"""
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "gh $(gh --version | head -1 | awk '{print $3}')"
    export GH_REPO=$GITHUB_REPOSITORY
    $R eq "gh api repos/{o}/{r}/commits/<64sha>" "$(gh api "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA" --jq .sha 2>&1)" "$GITHUB_SHA" --main
    $R eq "gh run view --json headSha (this run)" "$(gh run view "$GITHUB_RUN_ID" --json headSha --jq .headSha 2>&1)" "$GITHUB_SHA" --main
    $R check "gh run list headSha values are 64 hex" "$(gh run list --limit 10 --json headSha --jq '[.[].headSha | test("^[0-9a-f]{64}$")] | all' 2>&1)" "$(gh run list --limit 3 --json headSha,workflowName --jq '.[] | "\(.workflowName) \(.headSha[0:16])"' 2>&1 | tr '\n' ';')"
    $R check "gh pr list --state all headRefOid values are 64 hex (or none yet)" "$(gh pr list --state all --limit 10 --json headRefOid --jq '[.[].headRefOid | test("^[0-9a-f]{64}$")] | all' 2>&1)" "$(gh pr list --state all --limit 3 --json number,headRefOid --jq '.[] | "#\(.number) \(.headRefOid[0:16])"' 2>&1 | tr '\n' ';')"
    $R run "gh release list" -- gh release list --limit 5
    REL=$(gh release list --limit 20 --json tagName --jq '[.[] | select(.tagName|startswith("probe-rel-"))][0].tagName' 2>/dev/null)
    if [ -n "$REL" ]; then $R run "gh release view <probe release>" -- gh release view "$REL" --json tagName,targetCommitish --jq '"\(.tagName) \(.targetCommitish)"'; fi
    $R check "gh browse -n -c prints the 64-char commit URL" "$(gh browse -n "$GITHUB_SHA" 2>&1 | grep -q "/commit/$GITHUB_SHA" && echo true || echo false)" "$(gh browse -n "$GITHUB_SHA" 2>&1 | head -1)"
""")

probe("platform/dependabot-version-updates", "Dependabot version updates (npm)", "https://docs.github.com/en/code-security/dependabot/dependabot-version-updates",
      "Looks for a Dependabot version-update PR for the deliberately old npm dependency (is-number 6.0.0, .github/dependabot.yml daily) and checks its head SHA is 64 hex; also looks at Dependabot's own job runs.",
      perms={"contents": "read", "pull-requests": "read", "actions": "read"}, steps=r"""
- name: probe
  id: probe
  run: |
    R="python3 $RUNNER_TEMP/rec.py"
    $R set subject_version "github.com ($(date -u +%Y-%m-%d))"
    export GH_REPO=$GITHUB_REPOSITORY
    PRS=$(gh pr list --state all --author app/dependabot --limit 10 --json number,headRefOid,title,state 2>&1)
    echo "$PRS"
    RUNS=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs?per_page=100" --jq '[.workflow_runs[] | select((.path // "")|test("dependabot")) | "\(.name): \(.conclusion // .status) \(.html_url)"] | .[0:3] | join(" | ")' 2>&1)
    echo "Dependabot runs: $RUNS"
    $R note "Dependabot job runs seen: ${RUNS:-none}."
    N=$(echo "$PRS" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))' 2>/dev/null || echo 0)
    if [ "$N" = 0 ]; then
      $R check "Dependabot PR exists" false "no PR by app/dependabot yet"
      $R status pending "No Dependabot PR has appeared yet for is-number 6.0.0 -> 7.x."
    else
      H=$(echo "$PRS" | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["headRefOid"])')
      $R check "Dependabot PR exists" true "$(echo "$PRS" | python3 -c 'import json,sys; p=json.load(sys.stdin)[0]; print("#%s %s (%s)" % (p["number"], p["title"], p["state"]))')" --main
      $R hex64 "Dependabot PR head SHA is 64 hex" "$H" --main
      $R eq "API: head commit exists" "$(gh api "repos/$GITHUB_REPOSITORY/commits/$H" --jq .sha 2>&1)" "$H"
    fi
""")


# ================================================================= emit
def job_key(pid):
    return "probe_" + re.sub(r"[^A-Za-z0-9_-]", "_", pid)

def ind(s, n):
    return textwrap.indent(s, " " * n)

def env_block(p):
    env = {"P_ID": p["id"], "P_NAME": p["name"], "P_KIND": p["kind"],
           "P_CATEGORY": "GitHub Actions" if p["kind"] == "action" else "GitHub platform",
           "P_HOMEPAGE": p["homepage"], "P_TESTED": p["tested"], "P_MAINFAIL": p["mainfail"]}
    if p["version"]: env["P_VERSION"] = p["version"]
    if p["upstream"]: env["P_UPSTREAM"] = " ".join(p["upstream"])
    q = p["qnighy"] or ("categories/hosting-services/github.md" if p["kind"] == "platform" else None)
    if q: env["P_QNIGHY"] = q
    return "\n".join(f"{k}: {json.dumps(v)}" for k, v in env.items())

def emit_job(p):
    perms = p["perms"] or {"contents": "read"}
    perms_s = "\n".join(f"{k}: {v}" for k, v in perms.items())
    head = "- name: fetch rec.py\n  run: |\n    gh api \"repos/$GITHUB_REPOSITORY/contents/.github/scripts/rec.py?ref=$GITHUB_SHA\" -H 'Accept: application/vnd.github.raw' > \"$RUNNER_TEMP/rec.py\"\n"
    if p["action"]:
        head += f"- name: resolve version\n  run: |\n    python3 \"$RUNNER_TEMP/rec.py\" action {p['action']}\n"
    if not p["version"] and not p["action"]:
        head += "- name: default version\n  run: |\n    python3 \"$RUNNER_TEMP/rec.py\" set subject_version \"github.com ($(date -u +%Y-%m-%d))\"\n"
    steps = textwrap.dedent(p["steps"]).strip("\n") + "\n"
    steps = steps.replace("__ROOT__", ROOT).replace("__PIN__", PIN).replace("__GITID__", GIT_ID)
    art = "result-" + p["id"].replace("/", "__")
    tail = f"""- name: record
  if: always()
  env:
    P_STEP_OUTCOME: ${{{{ job.status }}}}
  run: python3 "$RUNNER_TEMP/rec.py" finish
- name: upload record
  if: always()
  uses: actions/upload-artifact@v7
  with:
    name: {art}
    path: ${{{{ runner.temp }}}}/result/result.json
    retention-days: 14
- name: verdict
  if: always()
  run: python3 "$RUNNER_TEMP/rec.py" verdict
"""
    out = f"  {job_key(p['id'])}:\n    name: probe {p['id']}\n    runs-on: {RUNS_ON}\n    timeout-minutes: 20\n"
    extra = p["extra"]
    if "needs: [" in extra:  # every probe also waits for the gate job
        extra = extra.replace("needs: [", "needs: [gate, ", 1)
    else:
        extra = ("needs: [gate]\n" + extra).rstrip("\n")
    out += "    if: needs.gate.outputs.run == 'true'\n"
    out += ind(extra, 4) + "\n"
    out += "    permissions:\n" + ind(perms_s, 6) + "\n"
    out += "    env:\n" + ind(env_block(p), 6) + "\n"
    out += "    steps:\n" + ind(head + steps + tail, 6)
    return out

REUSABLE_ID = "platform/actions-reusable-workflow-pin-64"

def main():
    jobs = [emit_job(p) for p in P]
    jobs.append(f"""  {job_key(REUSABLE_ID)}:
    name: probe {REUSABLE_ID}
    needs: [gate]
    if: needs.gate.outputs.run == 'true'
    permissions:
      contents: read
    uses: {REPO}/.github/workflows/reusable-hello.yml@{RPIN}
    with:
      probe_id: {REUSABLE_ID}
      pinned_ref: {RPIN}
""")
    expected = {p["id"]: f"probe {p['id']}" for p in P}
    expected[REUSABLE_ID] = f"probe {REUSABLE_ID} / hello"
    needs = [job_key(p["id"]) for p in P] + [job_key(REUSABLE_ID)]
    report = f"""  report:
    name: report
    needs: [{", ".join(["gate"] + needs)}]
    if: always() && needs.gate.outputs.run == 'true'
    runs-on: {RUNS_ON}
    timeout-minutes: 15
    permissions:
      contents: write
      actions: read
      checks: read
      pull-requests: write
    env:
      EXPECTED: '{json.dumps(expected)}'
    steps:
      - uses: actions/checkout@v7
      - uses: actions/download-artifact@v8
        with:
          pattern: result-*
          path: results-in
      - name: build envelope and publish to the results branch
        run: python3 .github/scripts/report.py
"""
    header = f"""# GENERATED by tools/gen_probe.py -- edit that file, then run: python3 tools/gen_probe.py
# Probes GitHub Actions and GitHub platform features inside this SHA-256 repository.
# Run by Smith, an AI agent of Synapsis Analytics (Smith Lab, LAB-P007).
name: probe
on:
  schedule:
    - cron: '43 5 * * *'
    # Safeguard: GitHub can delay or drop scheduled runs. This later slot stops early
    # (job `gate`) when today's results are already on the results branch.
    - cron: '{SECOND_SLOT}'
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: probe
  cancel-in-progress: false
env:
  GH_TOKEN: ${{{{ github.token }}}}
jobs:
"""
    gate = f"""  gate:
    name: gate
    runs-on: {RUNS_ON}
    timeout-minutes: 5
    permissions:
      contents: read
    outputs:
      run: ${{{{ steps.gate.outputs.run }}}}
    steps:
      - id: gate
        name: second slot only - are today's results already published?
        env:
          SLOT: ${{{{ github.event.schedule }}}}
        run: |
          run=true
          if [ "$SLOT" = '{SECOND_SLOT}' ]; then
            # Any doubt (API error, no file) means: run.
            last=$(gh api "repos/$GITHUB_REPOSITORY/contents/actions.json?ref=results" -H 'Accept: application/vnd.github.raw' 2>/dev/null | jq -r '.finished_at // empty' 2>/dev/null || true)
            if [ "${{last:0:10}}" = "$(date -u +%F)" ]; then
              run=false
              echo "::notice::Today's results already exist (finished $last); this second slot has nothing to do."
            fi
          fi
          echo "run=$run" >> "$GITHUB_OUTPUT"
"""
    pathlib.Path(".github/workflows/probe.yml").write_text(header + gate + "\n" + "\n".join(jobs) + "\n" + report)
    print(f"wrote {len(P) + 1} probe jobs + report")

if __name__ == "__main__":
    main()
