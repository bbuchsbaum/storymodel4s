# Try the same mapper on an annotated film or collection

Use this experimental route to ask two questions about each unit of recall. Where was the
speaker in the story at the **opening**? Which event did they most directly **refer to**?
They can differ. A speaker may finish one event, describe another, then refer back to an
earlier event in an aside. The bundle preserves both answers and the ordered mentions.

This is the `cross-film/v1` recipe. It needs a scene inventory, no reference labels or
recall times. It does not extract scenes from raw video. The
[existing preview](preview-quickstart.md) and its packs keep their own recipes.
In the [matched tuning comparison](../refactor/evidence/cross-film-20261212/README.md),
the new reader improved opening agreement on Sherlock and reduced referent agreement
on nine of ten FilmFestival titles. No variant met the
[selection rule](../plans/2026-12-12-cross-film-mapping.md). Use the existing preview
for milestone 1 and this route to study the experimental reader.

## Try it offline

Follow the [installation instructions](preview-quickstart.md#install) in a normal clone.
Run these commands at the repository root. The demo uses the admitted synthetic example
and **stub answers**. The stubs deliberately change an opening and leave the referent
unresolved on the second pass. This lets you see a change and a fallback on the same unit.

```sh
work="$(mktemp -d)"
python3 tools/preview/run_crossfilm.py "$work/pack" "$work/run" --demo automatic
python3 tools/preview/run_crossfilm.py "$work/pack" --verify "$work/run"
```

Expect three sessions, 14 units, zero processing failures and 14 flags for optional review.
The verifier regenerates the requests, decisions, bundles, receipts and both tables with
no model access. It checks the result files byte for byte and rejects extra entries or symbolic links.
To run the same example with pre-existing units, use new paths.

```sh
python3 tools/preview/run_crossfilm.py "$work/given" "$work/from-units" --demo supplied
python3 tools/preview/run_crossfilm.py "$work/given" --verify "$work/from-units"
```

Here the supplied boundaries match the segmenter's output by construction. The input
and recording keys remain distinct. For real data, evaluate changes of segmentation
separately, using aligned spans on the original common transcript. Never transfer scores
or recordings by matching unit numbers across segmentations.

## Bring your own study

Keep all files in private storage. Create `PACK/input/` with these files.

- `source.csv` and `parts.json` use the [timed annotation format](../plans/2026-11-10-common-recorded-pipeline-design.md#source).
  Each eligible row belongs to a scene. Give a scene a unique number across the source,
  and supply collection numbers for films in a multi-film study. Row ordinals determine
  source order. Mark rows such as titles that cannot be chosen with `target=no`. Keep
  untimed actions untimed. Provide each part's clock. A silent action can be a target.
- A UTF-8 transcript per session if you want [automatic segmentation](ordinary-transcripts.md).
  Keep paths relative to the input directory and inside it.
- `manifest.json` names each session once. For example, to request the same model and
  chunk size used in the tuning comparison, use the following format.

```json
{
  "schema": "storymodel4s.agentmapping.cross-film-study/v1",
  "model": "claude-opus-5-5",
  "chunkSize": 30,
  "sessions": [
    {"participant": "p01", "session": "recall", "transcript": "p01.txt"},
    {"participant": "p02", "session": "recall", "units": [
      {"u": 1, "row": "a", "text": "TOKEN_A"},
      {"u": 2, "row": "b", "text": "TOKEN_B"}
    ]}
  ]
}
```

Replace the tokens with the original unit texts. Each session chooses exactly one input
form. Use consecutive nonnegative integer unit numbers and distinct string or integer
row keys. Use letters, digits, underscores and hyphens for names, starting with a letter
or digit. Each `participant_session` file stem must be unique. Unit, session and source
identities are checked before replay. For automatic segmentation the unit number and row
key are one-based positions.

Optional `supplement` entries at the top of the manifest supply extra text. `rows` maps
eligible row numbers to aligned dialogue or details, `scenes` maps eligible scene numbers
to summaries, and `unaligned` maps film numbers to speech without row links. Use string
keys, with `"0"` for unaligned speech in an inventory with no film level. Unaligned speech
is available to the first reader. It never supplies a row citation.

### Inspect the inputs and control live calls

Each first request shows the whole annotated source and one complete recall session,
even when only a small chunk needs answers. The source and session must fit in the
model's context. To inspect the first requests locally before choosing whether to send
the data, use a new private output file. Here `PACK` stands for the path you created.

```sh
umask 077
sbt "pipeline/runMain storymodel4s.pipeline.agentmapping.agentCrossFilm prepare PACK/input PACK/cache full PACK/inspect.json"
```

Only run the next command if you have permission to send **all** that material to
Claude through the subscription client. It writes recordings under `PACK/cache/` and
requires a new output directory with an existing parent.

```sh
python3 tools/preview/run_crossfilm.py PACK OUT --live --policy full
```

- `first` asks for both primary answers, their confidence and alternatives, an opening
  phrase, and later mentions or moves. It makes no second requests.
- `uncertain` also compares candidates when either field lacks confidence or the lower
  confidence is below 0.8. Confidence and alternative weights are raw model reports.
- `full`, the default for this experiment, also compares candidates on a reported move
  or a disagreement between fields. One comparison request covers one target, up to two
  neighbouring recall units on either side, and shuffled source candidates. Candidates
  include the proposed scenes, eligible same-film neighbours in source order, alternatives
  and mentioned scenes. Fewer than two distinct candidates means no extra call.

Budget for up to one second request per input unit plus retries. With `full`, the
[tuning runs](../refactor/evidence/cross-film-20261212/diagnostics.md#review-load-and-cost)
sent 298 of 802 Sherlock units and 791 of 1,687 first-session FilmFestival units for
a second reading. Other films and unit boundaries may change that share.
The default is one client at a time. `--jobs 4` permits up to four. To resume an interrupted live run,
repeat the command with `--resume`. The driver checks the request list and prior attempts.
Use a fresh pack for a new experiment. Changing policy can change the second request list.

## Reproduce and inspect

```sh
python3 tools/preview/run_crossfilm.py PACK --verify OUT
python3 tools/preview/run_crossfilm.py PACK REBUILT --offline --policy full
```

The first command reads the policy from the saved run. Use the original policy for the
second. Offline is the default. Missing or mismatched recordings stop replay.

| File under the result directory | What to look for |
|---|---|
| `units.tsv` | One row per unit, its text and both final assignments. Scene, film only, no assignment and failed processing are distinct. |
| `review.tsv` | Two rows per unit. Filter on `review` or `decision`. Compare original and final choices, the cited phrase, competing source rows and the stated contrast. |
| `bundles/` | A checked Scala bundle per session, readable with [read_bundle.py](../../tools/agentmapping/read_bundle.py). |
| `receipt.json` | Session bindings, response hashes, retry and omission counts, ordered mentions, triggers, candidates and decisions. |
| `preview.json` | Hashes, per-pass client usage, unit and review counts. Recorded call totals describe the cached exchanges. Replay makes zero new model calls. |

Text fields in the TSVs use the [preview escaping rules](../../tools/agentmapping/bundle_table.py).
Read them as text. The phrase offsets in `receipt.json` are half-open UTF-16 offsets
within the unit. A move advances the narrative to a new event, including a return.
A mention records an aside. The ordered `path` includes both. Use the explicit roles in
`mentions` to tell them apart.

A changed answer needs a matching quote, an eligible row in each of two distinct scenes,
a contrast and a unique highest alternative weight. The opening quote must start at the
beginning of the unit. Each field can change independently. These checks establish where
the evidence came from. The model can still misinterpret it. A tie, missing evidence or
invalid comparison preserves the first answer and flags the unit. A flag does not require
human input for replay.

Exit 0 means complete output, 1 means saved output with unresolved processing or mapping
failures, and 2 means refusal. A failed execution may leave private diagnostics in a
hidden `.OUT.partial-*` directory beside the intended output. Store the input, recordings,
diagnostics, tables and results together under the study's access restrictions.
