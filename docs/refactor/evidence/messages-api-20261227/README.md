# API-key transport rehearsal, 2026-12-27

Run from a standalone checkout with the [preview prerequisites](../../../guide/preview-quickstart.md).
No key, model client or private inputs are required.

```sh
python3 -B docs/refactor/evidence/messages-api-20261227/rehearse.py
python3 -B -m unittest discover -s tools/agentmapping -p test_messages_api.py
sbt -batch 'providerAgent/testOnly storymodel4s.provider.agent.TextExchangeSuite'
```

[The rehearsal](rehearse.py) replaced the HTTPS connection with scripted replies from the
admitted three-unit study. The real Python driver attempted two prompts and one parse retry.
The real Scala import and bundle commands read all three exchanges and recovered referent
scenes 10, 30 and 30. The bundle and receipt both named `anthropic-messages-v1`. A second
pack copied from the completed cache verified offline with an identical bundle and table.
Removing one record caused a refusal before verification. The transport made zero network
calls. This tests the integration boundary. It establishes neither live service availability
nor mapping accuracy.

The Python writer and Scala importer share [one synthetic
record](../../../../provider-agent/src/test/resources/harness-cache/messages-record.json).
The subscription fixture remains unchanged. Each of these single changes compiled, failed
the named test and left the other tests in its suite passing.

| Change | Test | Siblings passing |
| --- | --- | ---: |
| Check only for an empty credential | `test_missing_and_invalid_key` | 12 |
| Ignore the response byte limit | `test_malformed_big_or_duplicate_response_is_never_recorded` | 12 |
| Ignore the stored API version | `test_bad_profile_never_falls_back_to_a_live_call` | 12 |
| Ignore the recorded stop reason | `an incomplete API reply is never admitted as a natural stop` | 13 |
| Omit exact model comparison | `an API recording must name exactly the requested model` | 13 |
