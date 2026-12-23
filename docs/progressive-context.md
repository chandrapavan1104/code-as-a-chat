# Progressive context and command routing

Release #99 is the comparison point. Disable the new paths with
`GAJALA_PROGRESSIVE_CONTEXT=0` and restart. The toggle leaves original messages,
conversation projections, operation receipts and usage history intact.

## What changes

1. Exact commands still go first. A small local nearest-example matcher then
   checks common multilingual patterns. Similarity proposes a family only.
   Exact action words and unique catalog matches are required, with a fresh
   resolution before a home write. The ordinary permission and confidence
   gates still apply. An unknown command returns to normal planning.
2. Selected single-domain requests get the relevant tool catalog. Home switch
   planning starts with the required guarded catalog read. A structured success
   with matching device and state can supply the final answer directly.
   Unsupported decisions expand to the original context and available tools.
   A different requested target or polarity cannot be issued by the narrow
   planner. Compound actions and coding retain full planning.
3. Ordinary answer-only drafts can omit unrelated older question/answer pairs
   and observations. Explicit constraints, relevant sources, recent turns and
   the original full package remain available. References, retries, quotes,
   active work and uncertain parsing keep full context. Draft tool requests
   are discarded before full planning. No chat migration or deletion is required.
4. Run usage includes provider-reported tokens, optional cached input counts,
   and named prompt sections measured in characters. Cached tokens are a subset
   of input. Missing cache counts are unknown. The CLI's own wrapper and
   schema can also contribute tokens. Character measurements do not claim to
   reproduce provider tokenization. No extra prompt copies are stored.

## Synthetic comparison

The same generated conversation, temporary databases, Codex Luna, and simulated
device executor were used for both releases. The benchmark disables Jev, Gemini
and alternate models to isolate the Codex router. One representative run per
case is shown. Latencies vary and omit phone networking and physical execution.
These are total reported input tokens, including any cached input.

| Case | #99 tokens | Updated tokens | #99 elapsed | Updated elapsed |
|---|---:|---:|---:|---:|
| mbr fan on cheyyu | 46,942 | 0 | 12.622 s | 0.033 s |
| Please activate the MBR fan | 46,955 | 0 | 7.533 s | 0.003 s |
| Would you switch the MBR fan to on? | 61,823 | 10,094 | 14.817 s | 3.659 s |
| Explain photosynthesis in one sentence | 9,328 | 7,234 | 4.659 s | 4.362 s |
| Why does that happen? Include the experiment label | 9,331 | 9,333 | 3.742 s | 4.760 s |

The baseline failed to act on the second phrase. The candidate completed the
simulated action. Both follow-up answers preserved Iris-24 and the correct topic.
The initial narrow planner expanded unnecessarily on the third case. Reading
the mandatory catalog first brought the retest down to a single model call.
The follow-up retained full context and showed no token savings or speedup.

To repeat, run the following in the repository root with its virtual environment
active. This uses live Codex quota. Optional case names are telugu, home,
scoped, chat and followup. To compare an earlier release, run from that release
with PYTHONPATH set to its root and pass the absolute path to this same script.

```sh
PYTHONPATH=. python3 scripts/benchmark-context.py
```
