# Nostr announcement ledger

Every public announcement for this repository is recorded here before it is
considered done. Announcements are English only, link to verifiable GitHub
evidence, and are published with `nostr-post "<text>"` (local signer at
`127.0.0.1:9191`). The command takes the text as its only argument — it does
**not** parse flags, so `nostr-post --help` publishes the literal string
`--help`.

Policy v2 (2026-12-22): announce releases, milestones, security notes and the
occasional headline feature only — not every PR. Rows 0–45 were written under
the old every-PR policy and stay as history; do not use them as a template.

| # | Event type | GitHub identifier | Published (UTC) | Nostr event id | Status |
|---|---|---|---|---|---|
| 0 | accidental probe | `--help` literal | 2026-12-21T00:59Z | `5ad7b89948f2c79ad56c0c6b65ed7814ad8d482f25d353e2a42b42c5cb320b8b` | Published (accidental, no deletion route on the signer) |
| 1 | Phase 0 milestone | PR #2 | 2026-12-21T03:28Z | `9ea23e76bfcfc039bd75214898db643c0e93f9d662ce325803d84292e0896734` | Published |
| 2 | Phase 1 milestone | PR #3–#7 | 2026-12-21T03:28Z | `adff84b9deaccefd5a43141a247bb84d233bdf187ae67bc80e011356c80b7e03` | Published |
| 3 | Phase 2 evaluation foundation | PR #8, #9 | 2026-12-21T03:28Z | `a6c7d669a6c78315137a00721d509dc2092333859b764199981ae74327e93dec` | Published |
| 4 | Pull request opened | PR #10 | 2026-12-21T03:28Z | `5b48f06163d772861c65e7713c8ad29e0ee9d302b8b5fb912347c479b00a5532` | Published |
| 5 | Pull request merged | PR #10 (`3c0f66e`) | 2026-12-21T03:41Z | `d27b390122cdd1f31ec2a824040aab70ead378d42eafa5cf5fcac95dd96320b5` | Published |
| 6 | Pull request opened | PR #11 (L-001) | 2026-12-21T04:13Z | `7838aa624d8c98a9d45cdfeff26f6059e760503a5eadad9314a23668f120b0c8` | Published |
| 7 | Pull request merged | PR #11 (`3cf17e4`) | 2026-12-21T04:13Z | `3c728c4cc00e5710d4ccefd269099ea6f068e6289bfafecd7bb7b24b0935cff6` | Published |
| 8 | Pull request opened | PR #12 (L-002) | 2026-12-21T05:13Z | `ca377a0468abfbdc5316639583210f303a0b1e79c077320c9b99e7e563cacd0c` | Published |
| 9 | Pull request merged | PR #12 (`6f8a296`) | 2026-12-21T05:13Z | `f7c2e434504e4c2aaf8a7b3287577dacab65b4db4af643d1c02012fec30b5c4b` | Published |
| 10 | Pull request opened | PR #13 (L-003) | 2026-12-21T05:46Z | `d264cc33edc8ce84455b39e633bf55c2a28fdf7c7db469d93c4a6e10e9ed16e5` | Published |
| 11 | Pull request merged | PR #13 (`8e489d9`) | 2026-12-21T05:46Z | `31b3f82979050ac9ec6b70e08e92ca20bddbfac84750210f04d685caab05bbde` | Published |
| 12 | Pull request opened | PR #14 (L-004) | 2026-12-21T06:12Z | `8f9ff950221c94337d4b236b43b973c20bc7a1a6b9bd61d635dd384255801f67` | Published |
| 13 | Pull request merged | PR #14 (`108f8c0`) | 2026-12-21T06:12Z | `1c1fa41ba356a32bfa7b10846f59151ac423cab76590272ececf93985e528ac5` | Published |
| 14 | Pull request opened | PR #15 (L-005) | 2026-12-21T07:06Z | `1bb7070667119b9e8119c4ee0e99ef4c625d2751f684586e1ad26c696067b9c7` | Published |
| 15 | Pull request merged | PR #15 (`9fa616d`) | 2026-12-21T07:06Z | `38746c8f5ac682918c246d15353410761ffd7d7e94b8b5e994d0d11f00662b19` | Published |
| 16 | Pull request opened | PR #16 (L-006) | 2026-12-21T07:47Z | `c2cda4322be53dce5b114ab02e5ce1669353068f87eaafed1170f58b576e9a00` | Published |
| 17 | Pull request merged | PR #16 (`7e5de58`) | 2026-12-21T07:47Z | `f1d16061b9521bb56ac7a845b70bad17733b74138325719288463bf5c4359c7b` | Published |
| 18 | Pull request opened | PR #17 (A-001) | 2026-12-21T08:25Z | `6fd9dd367fefe9d8c680a34ef8657a54ef6e028ff4fe961459c2c0bffe0f6b46` | Published |
| 19 | Pull request merged | PR #17 (`94124de`) | 2026-12-21T08:25Z | `03170eb0245ca88b9944d6f7687887d97478c36033304baa0743b7212e4dd18b` | Published |
| 20 | Pull request opened | PR #18 (A-002) | 2026-12-21T09:26Z | `f500baeff8c2c8f6e5b966ea08c874ecbc3457200d58e11474ef89c16e9285af` | Published |
| 21 | Pull request merged | PR #18 (`215f706`) | 2026-12-21T09:26Z | `8e5aeec9fa20f19963aaf24ac0d7def47cc9f883749a52cc207a9a99b4d9fba4` | Published |
| 22 | Pull request opened | PR #19 (A-003) | 2026-12-21T10:35Z | `362c1794f84f7e0bbf747617d4133dde329ab929cbb2ecb58b7d396b21e9e04c` | Published |
| 23 | Pull request merged | PR #19 (`015ea56`) | 2026-12-21T10:35Z | `1ab2ae7c0a2f6ac1aeb0d7a78de2e320e2585e9d27bbde09deaedf4c4e03f2e4` | Published |
| 24 | Pull request opened | PR #20 (A-004) | 2026-12-21T13:35Z | `0fbc8ae2e37ff8e94d3864cd96d4d9969b87438f38fbf7f703d121031793fce5` | Published |
| 25 | Pull request merged | PR #20 (`e8c4ae6`) | 2026-12-21T13:35Z | `d7f54f9a8da2e2099dc2bc25de5db402359ed2f34f6be390bfe1916810e13b48` | Published |
| 26 | Pull request opened | PR #21 (A-005) | 2026-12-21T14:20Z | `472a6f69f4981d2a37a0d654df11aab0960f35daaf20adadecb535949d8b809c` | Published |
| 27 | Pull request merged | PR #21 (`e7d9f93`) | 2026-12-21T14:20Z | `b0c2dfdf7c4452c26729d04133a04e31948b77299ba71053292d05f1179d65ac` | Published |
| 28 | Pull request opened | PR #22 (A-006) | 2026-12-21T15:10Z | `9828044d54a937cfa493171ea3ef033ab1e436a89b3457f5bf1297c4213ae9fd` | Published |
| 29 | Pull request merged | PR #22 (`51f78ef`) | 2026-12-21T15:10Z | `65957cead5f57c9c2e6c49fb24e33f6984052aa7c9ab7cfd5071fa32bb3834e3` | Published |
| 30 | Pull request opened | PR #23 (U-001) | 2026-12-21T16:09Z | `bfe9a586e326a4e8f0040e6eff089d321168c0168cae3fa28b80f2e81b387ce5` | Published |
| 31 | Pull request merged | PR #23 (`a19a050`) | 2026-12-21T16:09Z | `3381771b8c1e645fd0c0ba4a3074677570e8fbbc303862550b4c8d389449d138` | Published |
| 32 | Pull request opened | PR #24 (U-002) | 2026-12-21T17:23Z | `5e3c2932a3bc5e7311f1cec4a2bc1aac8ef2c7cc8b2c4398c15d433368096287` | Published |
| 33 | Pull request merged | PR #24 (`61291d0`) | 2026-12-21T17:23Z | `5bc4db81cb4fa22a0e1078066a94f3147c033bb33216decfdf422b525f7de19b` | Published |
| 34 | Pull request opened | PR #25 (U-003) | 2026-12-22T01:40Z | `7e50377f6ee45903139421b689e7b67eb7721753978a85237168265981da5337` | Published |
| 35 | Pull request merged | PR #25 (`69d7a1d`) | 2026-12-22T01:40Z | `a79d492f0fb8b57f71342d426562677b3deb6c522693f049c2840b62aafa6559` | Published |
| 36 | Pull request opened | PR #26 (U-004) | 2026-12-22T03:06Z | `03978174c4fe6683190701de93b6f72d9864e04e7658c908d44c93722df0ca91` | Published |
| 37 | Pull request merged | PR #26 (`cf3ec7b`) | 2026-12-22T03:06Z | `a5e50081afa895902dc29ffc65836491b0fc08accbddd49f975174e08fb4ba69` | Published |
| 38 | Pull request opened | PR #27 (U-005) | 2026-12-22T04:32Z | `7b5daa1f3adc780bd772711d89318bc8fee5bb98b989176bcbcd481bb00c6732` | Published |
| 39 | Pull request merged | PR #27 (`1d172ff`) | 2026-12-22T04:32Z | `01520f8c6fcbad9213402772c0a31c42ef7a876ce85afea64fbda5b7699b2456` | Published |
| 40 | Pull request opened | PR #28 (U-006) | 2026-12-22T05:37Z | `b16a638b2c63d0edf664752ea61b4335a4b3cf2dcfff050ab0fabc0bb0ec23b3` | Published |
| 41 | Pull request merged | PR #28 (`732250b`) | 2026-12-22T05:37Z | `fa6c6a201829ee3cad8f89c40f5d29b3bf13b55693561700b84f32c7504c4c8d` | Published |
| 42 | Pull request opened | PR #29 (audit hardening) | 2026-12-22T07:17Z | `a3bf970adace73a400a8228d6ea6c2831300648852109ebc19228d36f3bb9362` | Published |
| 43 | Pull request merged | PR #29 (`2420033`) | 2026-12-22T07:17Z | `66485677bf7c5150e15c3225c2fb493d026c1eb978c54705ce940ad6e8a5547a` | Published |
| 44 | Pull request opened | PR #30 (audit follow-up) | 2026-12-22T12:39Z | `4fd65f35e40ae0a05bba6e79ac6943ff13f7a4ecedc41877e66ae04e56c025a5` | Published |
| 45 | Pull request merged | PR #30 (`2c70e70`) | 2026-12-22T12:42Z | `c5c57a97e8971ea0c84d8a21e92644b48170a63700d5959c2ffbcc04897c6443` | Published |

## Rules (policy v2, 2026-12-22)

Announce only these event types:

| Event type | When | Limit |
|---|---|---|
| `release` | a `vX.Y.Z` tag is pushed and the release page exists | one per release |
| `milestone` | a roadmap phase is finished | one per phase |
| `security` | a security-relevant fix or advisory | as needed |
| `feature` | a user-visible capability lands before the next release | at most one per week, at merge only |

Do not announce: PR opened; PR merged for routine work (docs, tests, refactors,
chores, internal hardening); individual commits; a second post for a change
already announced. Several qualifying items in one day become one consolidated
post.

Never announce before the GitHub operation is verified (merge confirmed, CI
green, release page exists). Before publishing, check this table for the same
GitHub identifier. A failed or uncertain publish is recorded as `Failed` /
`Pending` with the reason; never mark it published without an event id.
No secrets, keys, private manuscript text, or unverified claims in the text.

Rows 0–45 predate this policy (every PR open and merge got a post) and are
kept as history, not as a template.
