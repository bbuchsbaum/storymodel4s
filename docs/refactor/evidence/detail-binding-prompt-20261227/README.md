# Two binding instructions, one reply grammar

Run the following from a standalone checkout with the [preview
prerequisites](../../../guide/preview-quickstart.md).

```sh
python3 -B docs/refactor/evidence/detail-binding-prompt-20261227/rehearse.py
python3 -B -m unittest discover -s tools/agentmapping -p test_detail_account.py
sbt -batch 'pipeline/testOnly storymodel4s.pipeline.agentmapping.DetailBindingSuite'
```

The [rehearsal](rehearse.py) used three scripted ferry sessions with 17 details. The original
and named prompts asked the same questions with the same row scope. Their system digests
were different.

| Instruction | System SHA-256 |
| --- | --- |
| Original (no flag) | `fe3d47094eba7d37858b17350486cf8d65ff4630cb6a3e21cd3643628420971b` |
| `detail-binding-prompt/v2` | `de12d87d05ab00d29105cc3ad692a973c47a63a926f0ad7511a5dd9d47431e3d` |

With only original recordings present, replay of the named recipe refused the missing
exchange and produced no account. After importing scripted answers under the new keys,
Scala replayed, verified and bundled the accounts. The independent reader recovered the
same scripted decisions and refused mixed producers. All three original accounts rebuilt
byte for byte even with both sets of recordings present.

All 13 Scala and five Python tests passed. Removing the recipe field from the Scala output
failed only `only the closed recipe labels the export and the account`. Falling back to
NarratedWorld for an unknown context failed only `unknown context stays local and the valid
adjacent item survives`. Each mutant compiled and its other 12 tests passed. Removing the
Python check for a missing name on a known prompt failed only
`test_closed_recipe_and_system_are_inseparable`, with four passing.

The [Friends demonstration](../three-study-20261220/README.md) motivated this change. Its
11 refusals remain part of the record. This rehearsal used no participant material, made no
model calls and cannot establish whether different instructions reduce refusals.
