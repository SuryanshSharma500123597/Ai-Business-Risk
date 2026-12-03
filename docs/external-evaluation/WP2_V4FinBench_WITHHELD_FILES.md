# V4FinBench protocol documents held locally

These frozen documents are **not in this repository** because they record machine-specific paths. They are
kept unchanged on the project owner's machine. They were not edited or redacted, so their freeze records and
hashes are unaffected. Links to them from other documents do not work here.

| File (in `docs/external-evaluation/`) | Bytes | SHA-256 |
|---|---|---|
| `WP2_V4FinBench_Protocol_Freeze_Proposal_draft4.md` | 49,043 | `6607e3f9ae4cbc54c091025d4cc5ae72145aaba92975ff4a76c35857a2b37fc6` |
| `WP2_V4FinBench_Protocol_FREEZE_RECORD.md` | 4,354 | `f01770afcc72e108ea6c54349a0db8264f994d53c64011bfd82226969bba2094` |
| `WP2_V4FinBench_Protocol_Freeze_Proposal_draft5.md` | 51,212 | `d4833ec07844082d859d3fd8969831b52f9140730ca972800b2fdebeb10db964` |
| `WP2_V4FinBench_Protocol_FREEZE_RECORD_draft5.md` | 8,693 | `399c4db60aaf5c1a7443c9eb89e0677919da0656f592b97284bea73815ec4558` |

## Notes

- The test that reads the Draft 5 document skips when the file is absent.
- `scripts/v4finbench_hgb_distress.py` now derives the interpreter and virtual-environment paths at run
  time. The recorded `VERIFIED` preparation run used the earlier text, with the paths written out
  (SHA-256 `b932313941dac9400e277c463b6ec7c7ee6c4068b9fa1059729862f9e9160193`). On the owner's machine the
  derived values equal the earlier ones; the preparation was not run again.
- The local history was rebuilt before its first push. Commit IDs quoted in older records refer to the
  history before that rebuild.
