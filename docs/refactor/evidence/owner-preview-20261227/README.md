# Offline rehearsal of the owner walkthrough, 2026-12-27

The [walkthrough](../../../guide/owner-preview.md) ran on the same two tuning sessions used
for the [three-study demonstration](../three-study-20261220/README.md). The owner still
needs to run it from the written instructions to decide usability. This rehearsal concerned
scene assignments. A detail extraction can have omissions even on a resolved scene row.

| Study | Units | Narrative and referent differ | Unresolved rows | Failed chunks | Calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 173 | 8 | 0 | 0 | 0 |
| FilmFestival | 325 | 11 | 0 | 0 | 0 |

The two commands in the guide compared the bundles and table against a second offline
build. The ordered table SHA-256 digests were
`7bd885f2315d954d396364e829063db9c6962b86b711f462bba995570fc42f39` for Sherlock and
`a62c034d930d840427b7d7bc698f42cb5d4463a56b77bc2a85bf77e17620375b` for FilmFestival.
A separate HTML parser compared the five cells of each of the 498 rows with the decoded
TSV, including film and scene labels and explicit no-source decisions. All matched.
This checks rendering and reproducibility. It supplies no evidence of mapping accuracy.

The program accepts no live mode. It checks the relative file names, tuning membership
and byte digests of the selected packs before starting replay. No other session is needed.
Private pages and bundles stay under the existing ignored data root.

Run the invented controls with
`python3 -B -m unittest discover -s tools/preview -p test_owner_preview.py`.
All 14 passed. Each of four changes compiled and failed only its named test, with the other
13 passing in each run.

| Change | Test |
| --- | --- |
| Ignore the file list | `test_unknown_member_stops_before_content` |
| Ignore the byte digest | `test_changed_bytes` |
| Accept a reported model call | `test_unexpected_call` |
| Accept a difference during verification | `test_disagreement_with_saved_run` |
