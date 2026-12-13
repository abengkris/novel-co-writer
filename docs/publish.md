# Release and Publication

This document covers two things that are often confused: a **release** (a commit plus a
tag on GitHub) and **publication** (uploading artifacts to PyPI so that `pip install
novel-co-writer` works).

## Release flow

1. Raise the version in three places — `novel.py` (`VERSION`), `pyproject.toml`
   (`version`), and `SKILL.md` (`version:`) — then sync the mirrors:
   `python3 scripts/sync_skill.py`.
2. Merge the `## Unreleased` block in `CHANGELOG.md` into a single heading
   `## <version> — <date>`.
3. Commit the release, then create an annotated tag:

   ```bash
   git tag -a vX.Y.Z -m "Novel Co-Writer X.Y.Z"
   git push origin main
   git push origin vX.Y.Z
   ```

4. A `v*` tag triggers two workflows: `test.yml` (Python 3.9–3.14 matrix) and
   `publish.yml` (build + upload to PyPI).

Version guard: `publish.yml` fails when the tag name does not match the version in
`pyproject.toml`. That is deliberate — a PyPI version number cannot be reused, so a
wrong upload means raising the version again.

### Commit messages that quote a command

Do not put backticks inside `git commit -m "..."`. A shell inside double quotes still
runs the backtick content, so a sentence like "because `python -m` puts cwd" becomes
"because  puts cwd" — the command runs and its output is inserted as text. Worse,
`` `novel --version` `` inserts the output of whatever version happens to be installed.

Write the message to a file and use `git commit -F`, or use single quotes for a short
message without variables. If a message is already wrong and has not been shared,
`git commit --amend -F` fixes it.

## Verifying the package that is actually installed

This step is easy to skip, and skipping it makes the result lie: a test can claim "the
release package passes" while it runs the repo code.

The reason is that `python -m` puts the working directory at `sys.path[0]`. Running
`python -m sync_client` from the repo root makes the local `sync_client.py` win over the
one installed from PyPI. `novel --version` can be fooled the same way, because it
imports `novel.py` from the cwd.

Run from **outside the repo**, with `PYTHONPATH` emptied, and stop if a module path is
not `site-packages`:

```bash
cd /tmp && rm -rf v && python3 -m venv v
./v/bin/pip install "novel-co-writer[sync]==X.Y.Z"
PYTHONPATH= ./v/bin/python - <<'PY'
import novel, sync_client, sync_merge
for m in (novel, sync_client, sync_merge):
    assert "site-packages" in m.__file__, f"{m.__name__} dari {m.__file__}, bukan paket terpasang"
    print(f"{m.__name__:12s} -> {m.__file__}")
print("versi:", novel.VERSION)
PY
```

That assertion is not a formality. It catches two failures that otherwise look correct:
a test running in the repo, and a test running against an old version installed on the
system. The printed strings in the block are the script's own; they stay as written.

## Publishing to PyPI (Trusted Publishing)

The package is uploaded over OIDC, with no token stored in the repo. The publishing
workflow is `.github/workflows/publish.yml`.

### Once only: register the pending publisher

Before the project exists on PyPI, register a *pending publisher* at
<https://pypi.org/manage/account/publishing/>:

| Field | Value |
|---|---|
| PyPI Project Name | `novel-co-writer` |
| Owner | `abengkris` |
| Repository name | `novel-co-writer` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

Those values are not guesses: the `publish` run prints its OIDC claims, and all five
fields above match them exactly —

```text
repository       : abengkris/novel-co-writer
repository_owner : abengkris
workflow_ref     : abengkris/novel-co-writer/.github/workflows/publish.yml@refs/tags/v2.34.1
environment      : pypi
```

If the environment field is left blank in the PyPI form, `environment: pypi` in
`publish.yml` must be removed too — the two have to agree.

A pending publisher does **not** reserve the name until it is actually used for a first
upload; if someone else registers that name first, this registration lapses. Run the
release soon after registering.

### Every release after that

Just `git push origin vX.Y.Z`. The `publish` job will:

1. check that the tag matches the version,
2. build the sdist + wheel,
3. check the metadata (`twine check --strict`),
4. upload to PyPI with the OIDC identity.

After the first upload the pending publisher becomes an ordinary publisher, and there is
no extra configuration.

### Fallback: manual upload with a token

If Trusted Publishing is not ready yet (for example a first upload without a pending
publisher), use a one-time API token:

```bash
python -m build
python -m twine check --strict dist/*
python -m twine upload dist/*      # isi token pypi-... saat diminta
```

Never store a token in the repo, `.env`, or a script. If it is needed in CI, put it in a
secret (for example `secrets.PYPI_API_TOKEN`) and delete it again once the project is
registered.

## Trying it on TestPyPI

To prove the whole flow without touching real PyPI, point the workflow at TestPyPI with
`repository-url: https://test.pypi.org/legacy/`. TestPyPI has separate accounts and a
separate pending publisher; use a test version (for example `0.0.1`) so it does not
collide with real release numbers.

Verify the result:

```bash
pip install --index-url https://test.pypi.org/simple/ novel-co-writer
```