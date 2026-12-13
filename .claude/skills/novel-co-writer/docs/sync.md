# Syncing `.ncw/`

`sync_client.py` uploads the novel files to ncw-cloud encrypted. The server never sees
chapter content: the only things sent are `content_id` (a client-keyed HMAC over the
plaintext digest) and ciphertext.

## What is synced

Always: `chapters/*.md`, `scenes/*.md`, `.ncw/project.json`, `.ncw/codex.json`,
`.ncw/publishing.json`.

Never: `.ncw/workspace.json` (UI and sync state), `.ncw/history/` (local snapshots),
`.ncw/secrets.env` (keys).

A project without `.ncw/` (legacy layout) is not synced by these patterns; the legacy
files at the root are outside `SYNCED_PATTERNS`.

## Running it

```bash
pip install 'novel-co-writer[sync]'   # once, for AES-256-GCM

export NCW_API_BASE=https://api.novelcowriter.com
export NCW_API_TOKEN=ncw_live_...      # sync-scoped token
export NCW_PROJECT_ID=<project uuid on the server>
export NCW_SYNC_PASSPHRASE='your passphrase'
export NCW_SYNC_KDF_SALT='<users.kdf_salt, base64>'

python3 -m sync_client push --project /path/to/novel
```

Output: `revisi N: X diunggah, Y dihapus, Z diunduh, W tidak berubah`
(`revision N: X uploaded, Y deleted, Z downloaded, W unchanged`). The client writes this
line directly rather than through the catalog.

Exit codes: `0` success, `1` other failure, `2` a missing environment variable, `3`
conflict, `4` HTTP error, `5` input rejected before touching the network (for example a
new passphrase that is too short).

## What happens during a push

1. The local manifest is built and each file's `content_id` is computed.
2. `POST /v1/sync/<id>/plan` returns the files to upload, the files to download, and
   the conflicts.
3. Each upload is sealed (AES-256-GCM, AAD `projectId|path|file_uuid`) and sent
   straight to R2 through a presigned PUT URL. The signed size is the object size, not
   an estimate.
4. `POST /v1/sync/<id>/commit` verifies the size through HEAD and raises the revision.

## Conflicts

When the same file changed on two devices, the client **tries to merge first**, instead
of giving up immediately.

The three-way merge uses a common base: the file content at the last agreed revision,
stored in `.ncw/history/<name>.base`. Two edits in different paragraphs merge cleanly, and
both go up to the server in the same round.

When both sides edited the same paragraph, merging is impossible without discarding
someone's writing. The client then:

1. copies the local version to `.ncw/history/<name>.<stamp>.local`,
2. writes `<name>.conflict.md` holding both whole versions with the markers
   `<<<<<<< lokal` / `=======` / `>>>>>>> server`,
3. stops with exit code `3`.

The original file is **not overwritten**. No word is lost: the local version stays where
it is, and the server version is in the conflict file.

The rule that keeps this safe: one paragraph, one line. Hard-wrapped text makes a
line-level merge lose its precision, so the UI warns about it.

## Object format in R2

`IV (12 bytes) || ciphertext || tag (16 bytes)`. One object carries everything needed to
open it, so there is no side table that can go missing.

## Keys

`MasterKey` is derived from the passphrase and the account's `kdf_salt` with
PBKDF2-SHA256, 600,000 iterations, then HKDF-SHA256 splits it into three subkeys.
`SyncIndexKey` is used for `content_id`. `ProjectDEK` is stored in `.ncw/secrets.env`
(`NCW_SYNC_DEK`, mode 600) and is never uploaded. The key derivation is tested against
the reference TypeScript vectors, so it matches the browser and the server.

## Changing the passphrase

```bash
NCW_SYNC_PASSPHRASE='old passphrase' \
NCW_SYNC_NEW_PASSPHRASE='new passphrase, long enough' \
python3 -m sync_client passphrase --project /path/to/novel
```

The DEK does not change, so the manuscript on disk stays readable and the recovery code
still applies. What changes: the passphrase salt (`kdf_salt`) and every device's wrap,
because all of them are sealed under the key derived from the passphrase.

After a rotation, a device that is still registered uses the **new** passphrase. A device
that is not re-sealed has no wrap the new passphrase can open, so it cannot get back in
through the server.

### A narrower limit than it looks

Rotation stops a device that **does not have a DEK copy yet** from opening the
manuscript. It does **not** revoke a device that already holds the DEK, for reasons that
were tested against production directly:

1. `open_key` stops early when `NCW_SYNC_DEK` is on disk. A device that has synced once
   can still `push`/`pull` with **any** passphrase — the old one is accepted too, because
   the passphrase is not checked again once the DEK exists. Rotation never touches the
   files on that machine.
2. `NCW_SYNC_KDF_SALT` on that device keeps the old value. As long as the DEK is there,
   that blocks nothing. It only becomes a problem when the DEK is lost and the device has
   to re-derive: the old salt does not match the server salt. The fix is to fetch the
   salt from the server (`GET /v1/sync/<id>/key`) and run again with the new passphrase.

So the way to remove a device that already holds the DEK is not a passphrase rotation but
a **content key** rotation (a new DEK, the whole manuscript re-sealed). That does not exist
yet, and is not claimed to exist.