# Recall trees (experimental)

**Status:** experimental, 2026-12-18. These scripts are analysis code, not a library
surface. No module depends on them, and the mapper uses none of their output.

This folder asks two questions about Sherlock recall:

- Can a hierarchical tree be built reliably over a recall?
- Does pooling across people help?

The leaves are the human utterance segmentation of Musz & Chen (2022): 3,452 utterances from
17 participants. A tree is a nested family of contiguous utterance ranges. The idea comes from
the random tree model of Zhong et al. (arXiv 2412.01806). That model is not fitted here.

Results and limits are in three evidence READMEs:
[trees](../../../docs/refactor/evidence/recall-trees-20261218/README.md) (2026-12-18),
[node measures](../../../docs/refactor/evidence/recall-nodes-20261219/README.md) and
[recall-blind film mapping](../../../docs/refactor/evidence/recall-filmmap-20261219/README.md)
(both 2026-12-19).

## Arms

- **P1**: the main session read all 17 recalls, derived one pooled act > episode scaffold,
  and coded every utterance against it as runs.
- **P2**: an independent agent did the same from scratch
  ([`prompts/pooled.txt`](prompts/pooled.txt)).
- **Ia, Ib**: for each of the six tuning participants, two independent agents each built an
  agglomerative tree from that recall alone, as an indented outline
  ([`prompts/isolated.txt`](prompts/isolated.txt)).

A pooled tree is root > act runs > episode runs > utterances. A bare act code is a summary
utterance attached to the act node. Because the scaffold is shared, a node means the same story
stretch for every person. That shared identity is why the scaffold is kept: it serves as a
coordinate system for per-person node recall and compression. This run gave no evidence that
it makes trees more reliable (see the evidence README).

## Files

| File | Does |
|---|---|
| `build_leaves.py` | Musz & Chen workbook to `leaves.json` and the coder inputs |
| `trees.py` | parsing, coverage checks, labels to tree, three distances, random trees |
| `arms.py` | loads the four arms; reports and drops any tree failing coverage |
| `compare.py` | agreement with nulls, movie validity, shapes, label ARI: `results.json` |
| `matched.py` | top-k break F1 at P1's granularity: `matched.json` |
| `shared.py` | do isolated trees break at the same film points across people? |
| `validity.py` | a scaffold's codes against the human movie spans |
| `receipt.py` | numbers-and-hashes receipt for `docs/refactor/evidence/` |
| `nodes.py` | per-person recall, compression and order on a pooled scaffold (tuning six) |
| `receipt_nodes.py` | receipt for the 2026-12-19 run |
| `film_map_input.py` | P1 episode lines and film annotation, the only input the film mappers see |
| `filmmap.py` | residual consistency on recall-blind extents, against a mapping-error null |
| `receipt_filmmap.py` | receipt and README table for the film-mapping run |
| `test_trees.py` | known-answer tests on hand-built trees |
| `test_nodes.py` | known-answer tests for `nodes.py`, including the ratio circularity |
| `test_filmmap.py` | known-answer tests and null calibration for `filmmap.py` |

## Data and privacy

The coder inputs hold participant recall text. The codebooks and isolated trees paraphrase
it, and the label sets are codes derived from it. All of them stay in the ignored
`<data root>/sherlock/recall-trees-20261218/`, where `tools/data-root.sh` finds them. To point
the scripts elsewhere, set `RECALL_TREES_DIR`. Nothing in this folder contains recall text.
Design rule 14(d) holds.

The trees and labels cover all 17 participants, the checking and reserved sides of the Sherlock
partition included, because the question was about all transcripts. By owner ruling on
2026-12-18, nothing here informs mapper decisions on those sides.

## Run

```sh
T=tools/case-studies/recall-trees
uv run --with openpyxl python $T/build_leaves.py   # leaves and coder inputs
# coders: fill prompts/*.txt ({DIR} = the work dir, or indep/<S><a|b>) and run one agent each
python3 $T/compare.py
python3 $T/matched.py
python3 $T/shared.py
python3 $T/validity.py p1_labels.txt
python3 $T/validity.py p2/p2_output.txt "# LABELS"
python3 $T/receipt.py docs/refactor/evidence/recall-trees-20261218/receipt.json
python3 $T/compare.py results-20261219.json        # adds the level metric
python3 $T/nodes.py nodes-20261219.json
python3 $T/receipt_nodes.py docs/refactor/evidence/recall-nodes-20261219/receipt.json
python3 $T/film_map_input.py
# mappers: fill prompts/film_map.txt ({DIR} = the map dir, {OUT} = A/map.txt or B/map.txt)
python3 $T/filmmap.py filmmap-20261219.json
python3 $T/receipt_filmmap.py docs/refactor/evidence/recall-filmmap-20261219/receipt.json
bash tools/ci/python-tool-tests.sh $T
```

The coding steps are LLM agents (Claude Opus 5.5, one fresh context each), so they are not
deterministic. Every step after them is deterministic.
