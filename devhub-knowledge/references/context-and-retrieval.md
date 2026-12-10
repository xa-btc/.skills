# Context and retrieval

## Progressive packet

- **L0 identity**: project, request, time, health summary, active workflow.
- **L1 navigation**: ranked node IDs, titles, kinds, links, and why each matched.
- **L2 current state**: preambles, summaries, current claims, confidence, freshness, and next review dates.
- **L3 evidence**: full body excerpts, atomic claims, exact source locators, conflicts, and lineage for only the best matches.

Default to L2 and a bounded result count. Pin only critical intent, blockers, decisions, and safety constraints. Fetch L3 on demand.

## Search behavior

1. Use project, kind, status, and time filters before text search.
2. Rank exact title and tag matches ahead of summary/body and claim matches.
3. Expand through typed links only when useful to the question.
4. Include a small number of relevant recent learnings; never dump all learnings.
5. State when no evidence was found after searching titles, bodies, claims, sources, aliases, and linked nodes.

DevHub lexical retrieval is the dependable baseline. Before enabling semantic or hybrid retrieval, keep a representative query set with expected node IDs and measure recall@k plus mean reciprocal rank. Adopt a new index only when it materially improves the measured set without leaking excluded/private material. Cache embeddings by content hash and treat the cache as rebuildable, never durable knowledge.

## Synthesis output

Include an executive summary, ranked findings, agreements/themes, conflicts and tradeoffs, gaps, impact/effort priorities, recommendation, source manifest, and methodology. Preserve dissent and label inference. Save the synthesis as a node linked with `derived_from` to every substantial input.
