"""Prepare or stub the admitted third study. Synthetic responses exercise replay only."""
import argparse
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import crossfilm_run as r  # noqa: E402

EXAMPLE = HERE.parents[1] / "examples/agent-study/export"
MODEL = "stub-model-no-calls"


def prepare(directory, automatic):
    directory.mkdir(parents=True, exist_ok=False)
    for f in ["source.csv", "parts.json"]:
        shutil.copyfile(EXAMPLE / f, directory / f)
    sessions = []
    for entry in r.read(EXAMPLE / "index.json")["sessions"]:
        data = r.read(EXAMPLE / entry["file"])
        session = {k: data[k] for k in ("participant", "session")}
        if automatic:
            name = data["participant"] + ".txt"
            (directory / name).write_text(
                data["transcript"]["rawText"], encoding="utf-8"
            )
            session["transcript"] = name
        else:
            session["units"] = data["units"]
        sessions.append(session)
    r.write(
        directory / "manifest.json",
        dict(
            schema="storymodel4s.agentmapping.cross-film-study/v1",
            model=MODEL,
            chunkSize=2,
            sessions=sessions,
        ),
    )


def fake(u, word, second):
    if second:
        return dict(
            u=u,
            narrative=dict(
                scene=2,
                quote=word,
                row=3,
                rival=1,
                rival_row=1,
                contrast="stub 3/1",
                conf=0.9,
                alts=[[2, 0.9]],
            ),
            referent=None,
        )
    return dict(
        u=u,
        opening=word,
        narrative=1,
        narrative_film=None,
        narrative_row=1,
        conf=0.7,
        alts=[[1, 0.7]],
        referent=1,
        referent_film=None,
        referent_row=1,
        referent_conf=0.85,
        referent_alts=[[1, 0.85]],
        mentions=[],
    )


def stub(requests, cache, second):
    doc = r.check_requests(r.read(requests))
    if doc["model"] != MODEL or doc["recipe"] != r.RECIPE:
        raise ValueError("only for the synthetic study")
    cache.mkdir(parents=True, exist_ok=False)
    (cache / "requests.sha256").write_text(
        r.client.sha(requests.read_text(encoding="utf-8")) + "\n"
    )
    for job in doc["requests"]:
        prompt = job["prompt"]
        if ("CANDIDATES (shuffled" in prompt) != second:
            raise ValueError("wrong pass")
        lines = prompt.splitlines()
        units = []
        for u in job["units"]:
            prefix = f"[{u}] "
            (text,) = [
                json.loads(line[len(prefix) :])
                for line in lines
                if line.startswith(prefix)
            ]
            units.append(fake(u, text[:6], second))
        record = dict(
            model=MODEL,
            modelUsage=[MODEL],
            cliVersion="synthetic-no-client",
            binding=job["binding"],
            promptSha=r.client.sha(prompt),
            systemSha=r.client.sha(doc["system"]),
            seconds=0,
            usage=dict(
                input_tokens=0,
                output_tokens=0,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            ),
            result=json.dumps({"units": units}),
        )
        r.write(cache / (job["key"] + ".json"), record)
    return r.run(requests, cache)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=("automatic", "supplied", "first", "second")
    )
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    if args.operation in ("supplied", "automatic"):
        prepare(args.work / "input", args.operation == "automatic")
    else:
        print(
            json.dumps(
                stub(
                    args.work / f"{args.operation}.json",
                    args.work / "cache" / args.operation,
                    args.operation == "second",
                )
            )
        )
