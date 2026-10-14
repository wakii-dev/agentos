# `kb_golden_synth` — synthetic golden pack for the KB chatbot (T-8, T-18)

Everything in this directory is **invented for the test** and is therefore safe
to track in git. The other golden set (`services/runtime/ai/eval/kb_golden_build.py`)
is built from the real HR Q&A workbooks and writes to a **gitignored** `data/`
directory — that one must never be copied in here.

**Hard rule:** no real policy text, figure, document code, personal name, email,
phone number or org-unit name may be added to these files. Unit names are
deliberately fictional (`Khối Alpha` … `Khối Zeta`), contacts use the reserved
`.invalid` TLD (RFC 2606), and every amount is made up.

| File | What |
|------|------|
| `scopes.yaml` | 2 tenants × (1 tenant-wide + 3 business units), with aliases + SSO department codes |
| `documents.yaml` | the synthetic policies, in **ingest order** (load-bearing for the supersede cases) |
| `cases.yaml` | golden conversations + the retrieval golden (recall@5) + T0 intent examples |

Run it:

```bash
# as the CI gate (real Postgres, LLM mocked at the seam)
bash tmp/pgtest.sh services/tests/test_kb_golden_synth.py -q -p no:cacheprovider

# as a report
AGENTOPS_EMBEDDING_BACKEND=mock \
  python -m services.runtime.ai.eval.kb_golden_synth --report out.json
```

The runner is `services/runtime/ai/eval/kb_golden_synth.py` (+ `_pack` for
loading/seeding). Adding a case means editing YAML only — no code change.
