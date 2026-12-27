# Offline installation and study replay, 2026-12-27

The first ZIP came from clean commit `5a80e97c763246a1ebe2e18731cde0405a5c9c5e`.
It contained 227 files plus an inventory. The contents included 69 JARs, 108 notice
files, 24 Python files and exactly the 17 files of the admitted ferry example. The ZIP
omitted the data tree, participant recordings and cohort files. The [installation
guide](../../../guide/install-preview.md) becomes the README with links pinned to the build.

## Repeat on a clean revision

Use a standalone clone with the [source build prerequisites](../../../guide/preview-quickstart.md).
The builder rejects a dirty tree, a different JVM revision, changed dependency bytes and a
changed example. Use an unused destination outside the checkout.

```sh
(
  set -eu
  umask 077
  unset ANTHROPIC_API_KEY STORYMODEL4S_PREVIEW_HOME
  out=$(mktemp -d)
  sbt -batch pipeline/stageCliDistribution
  set -- pipeline/target/cli-distribution/storymodel4s-*/manifest.json
  test "$#" -eq 1
  python3 -B tools/preview/build_preview.py "$(dirname "$1")" "$out/preview"
  python3 -B docs/refactor/evidence/install-preview-20261227/rehearse.py "$out"/preview/*.zip
  printf 'ZIP and checksum in %s/preview\n' "$out"
)
```

The [rehearsal](rehearse.py) used macOS, Java 25 and Python 3.14. It verified the
checksum before unpacking into a directory with spaces. It limited the search path to
Java, Python and system utilities, with no sbt or model client. The three ferry bundles
and the 14-row table reproduced byte for byte. The hand calculation checked the views
for 17 details, 18 correspondence rows and six source rows.

The [direct API rehearsal](../messages-api-20261227/README.md) used the Python modules and
Java classes in this installation. Three simulated exchanges, including one parse retry,
yielded an identical bundle and table on offline verification. No network call took place.
The standalone installer also refused a private study before producing logs. Changing one
byte in the extracted first JAR caused both the integrity check and the offline study
command to refuse the damaged installation.

After review, the builder also checks each extracted byte count and digest by reading
through the finished ZIP before making it available. A synthetic test replaced one
seven-byte JAR between validation and copying. With the previous CRC and count check,
only `test_jar_changed_between_validation_and_copy_is_not_published` failed. The fixed
builder refused publication, and all eight builder and 12 runtime tests passed. Removing the checkout revision comparison
failed only `test_external_runtime_checks_revision_and_cleanliness`. Skipping the script
digest comparison for `run_study.py` failed only `test_same_length_script_edit`.
Both mutations compiled and the other 11 runtime tests passed each time. The first build's Python
tool command passed 1,143 tests and skipped two. The seven separate Friends guard tests passed.

## Separate private check

The [private procedure](../../../guide/install-preview.md#reproduce-the-private-demonstrations)
used this runtime with the clean checkout at the same commit. The command selected the
previously recorded development session for each study and made zero model calls. No new
worksheet was selected. All 27 files matched the [earlier
replays](../three-study-20261220/README.md#reproduction-checks) byte for byte, including
all six published receipt digests. Running `detail_views.py` on each bundle and reconstructed
account reproduced all three tables and their table receipt again.

| Study | Units | Details | Correspondence rows | Source rows | Files compared |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 173 | 400 | 405 | 1,000 | 13 |
| FilmFestival | 325 | 875 | 875 | 104 | 7 |
| Friends | 48 | 168 | 168 | 52 | 7 |

These runs check software and replay fidelity. They leave the owner's [usability
test](../../../guide/owner-preview.md), live API access and scientific accuracy untested.
The [new instructions](../detail-binding-prompt-20261227/README.md) are opt-in. The
11 Friends refusals in the original record remain unchanged. No tag or release was created.

The transport now checks this recipe pairing before either provider starts. The public
synthetic exports for both versions loaded, each with three sessions. Removing the new
check failed only `test_binding_recipe_is_checked_before_either_transport`. The other two
binding driver tests passed. The [Linux installation check](../../../../.github/workflows/install-preview.yml)
runs on Java 17 and Python 3.10 using the same ZIP rehearsal.
