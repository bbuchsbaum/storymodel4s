# Using a Claude API key for a study

Use this route only for data you may send to the provider. Each request includes the
exported system instructions and the entire prompt. A prompt can include full recall and
annotation text. The provider bills API usage separately from a subscription.

The [Messages API](https://platform.claude.com/docs/en/api/messages/create) receives one
non-streaming user message per attempt at `https://api.anthropic.com/v1/messages`. This
preview fixes the version at `2026-10-21` and the output limit at 8,192 tokens. It accepts
the model ID recorded by the export exactly. Pick a model your account can use and name
it in the study manifest before preparing the export. Do not edit an existing export.

## Prepare without spending

Start with your own prepared export from the [quickstart](preview-quickstart.md).
Set `study` to its parent directory. The commands use a new pack and keep the files private.

```sh
umask 077
mkdir "$study/api-cache"
python3 -B tools/preview/make_pack.py "$study/export" "$study/api-cache" "$study/api-pack" \
  --provider anthropic-messages-v1
```

Check the number of prompts and the export's model, `attempts`, and session list before
going live. One prompt can take up to `attempts` billed requests if a response fails the
export's parse rule. A binding export allows one attempt. The transport never automatically
retries an HTTP failure. Pack preparation never calls a model.

## Run with authorization

Use your secret manager to make `ANTHROPIC_API_KEY` available **only to the following
process**. This is the only provider credential needed. The [authentication
guide](https://platform.claude.com/docs/en/api/overview) describes the bearer header.
Keep the key out of command arguments, files, shell history and Git. The program passes
the key to the HTTPS endpoint and excludes it from Git, Java, sbt and subscription client
child environments. It ignores alternate base URLs in API mode and follows no redirects.

```sh
python3 -B tools/preview/run_study.py "$study/api-pack" "$study/api-result" \
  --provider anthropic-messages-v1 --jobs 1
```

Only a missing exchange needs the key. The default provider is still `claude-code-cli`.
Setting a key alone never opts into billing. Keep separate caches and pass the same provider
to pack preparation and the run. The program refuses a different provider on an API pack.
Exit 0 means complete, 1 means completed with findings, 2 means refused, and 3 means a
failure during the run. Keep the pack so you can reuse the replies.

For an already prepared **detail or binding export**, use the same transport with
`tools/agentmapping/run_export.py EXPORT CACHE --model MODEL --provider anthropic-messages-v1 --jobs 1`.
This is also a billed command. Supply the export's exact model. Import the resulting cache
with `agentHarnessImport` and use `anthropic-messages-v1` as the provider for every stage of
a new study. The existing three-study walkthrough always uses the frozen subscription
recordings. No API key is needed for those.

## Verify without credentials

```sh
python3 -B tools/preview/run_study.py "$study/api-pack" --verify "$study/api-result"
```

Verification gets the provider from the saved receipt and refuses missing records. To
produce a new result offline, supply both `--provider anthropic-messages-v1` and `--offline`
with a fresh output path. The table and bundles should match. The receipt's model call
count will be zero.

## If a request stops

The client writes a private empty `.pending` marker before sending. A marker without a
matching JSON record indicates an uncertain delivery, including a rejected or truncated
response. Stop other writers, review the provider's usage and the failure, and keep the
marker until you are willing to pay for another attempt. Only then move that one marker
out of the cache and retry with a new result directory. Completed records are reused.
Keep an intact cache when resuming. A new empty cache would lose this protection.

The importer requires a single text answer, a natural stop, a matching provider profile
and model, and valid token counts. Reasoning blocks are discarded. Unrecognized blocks,
tool responses, multiple text answers and oversized responses fail closed. The [engineering
rehearsal](../refactor/evidence/messages-api-20261227/README.md) uses synthetic HTTPS
responses. A live API account and its costs have not been tested.
