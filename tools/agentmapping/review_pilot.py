"""Make a private, two-pass opening-scene pilot in the ignored Sherlock tuning directory."""
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tuning_analysis as ta  # noqa: E402

CLUSTER = {30, 31, 33}


def sample(base, people, titles, seed=20261211):
    """Per participant draw one disagreement and one control, then blind and shuffle."""
    rng = random.Random(seed)
    cases = []
    for name, units in sorted(people.items()):
        p = name[:4]
        eligible = [
            x
            for (who, _), x in sorted(base.items())
            if who == p and CLUSTER.intersection(x["predicted"] + x["exact_targets"])
        ]
        for match in (False, True):
            x = rng.choice([x for x in eligible if bool(ta.exact(x)) == match])
            i = x["position"]
            gold, mapped = x["exact_targets"][0], x["predicted"][0]
            # Never reveal agreement by displaying the same label twice.
            choices = [
                gold,
                mapped if gold != mapped else rng.choice(sorted(CLUSTER - {gold})),
            ]
            rng.shuffle(choices)
            cases.append(
                (
                    dict(
                        before=units[i - 1].text if i else "",
                        target=units[i].text,
                        after=units[i + 1].text if i + 1 < len(units) else "",
                        choices=choices,
                    ),
                    dict(
                        participant=p,
                        position=i,
                        gold=gold,
                        mapper=mapped,
                        choices=choices,
                    ),
                )
            )
    rng.shuffle(cases)
    packet = {"items": [r for r, _ in cases], "scenes": titles}
    packet["id"] = ta.a.c.sha(json.dumps(packet, sort_keys=True))[:16]
    return packet, dict(id=packet["id"], items=[r for _, r in cases])


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Sherlock · Opening scene review</title>
<style>
body{max-width:740px;margin:5vh auto;padding:0 20px;background:#f6f5ef;color:#173b39;font:17px/1.55 system-ui}
small{font-weight:650;letter-spacing:.08em}h1{font:2em Georgia}article{padding:20px 26px;background:white;border-radius:12px}
.context{font-size:15px;color:#566}#target{font:1.3em/1.6 Georgia;border-left:4px solid #bc632e;padding-left:16px}
button,select{font:inherit;max-width:100%;padding:10px;border-radius:6px;margin:8px 0}
button{background:#105a55;border:none;color:white;padding:10px 20px;cursor:pointer}
button:disabled{opacity:.45}footer{font-size:14px;color:#466;margin:16px 0}summary{cursor:pointer}
</style><main><small id="progress"></small><h1>Where does the retelling begin here?</h1>
<p id="hint"></p><article><div class="context" id="before"></div><p id="target"></p>
<div class="context" id="after"></div></article>
<p><label for="choice" id="label">Opening scene</label><br><select id="choice"></select></p>
<details><summary>Scene guide</summary><ol id="guide"></ol></details>
<button id="next" disabled>Record and continue</button></main>
<footer>Private local review · Responses stay in this tab until downloaded. Finish both passes
before closing. Save the response file locally. It contains no transcript.</footer>
<script>
const packet = __PACKET__;
const el = id => document.getElementById(id), select=el('choice'), next=el('next');
const n=packet.items.length, answers=packet.items.map((_,i)=>({item:i+1}));
let step=0;
const title=s=>s+' — '+packet.scenes[s];
for(const s of Object.keys(packet.scenes)){
 const li=document.createElement('li'); li.textContent=packet.scenes[s];el('guide').append(li)
}
function show(){
 const i=step%n, item=packet.items[i], initial=step<n;
 el('progress').textContent='SHERLOCK   /   PASS '+(initial?1:2)+' OF 2   /   '+(i+1)+' OF '+n;
 el('hint').textContent=initial?'Choose the scene being narrated at the opening of the highlighted line. Use the surrounding lines for context. You can choose unclear.':
 'Which candidate fits the opening? If both are defensible, choose both. Some items contain a comparison scene added for this review.';
 for(const id of ['before','target','after'])el(id).textContent=item[id];
 el('label').textContent=initial?'Opening scene':'Your judgement';
 select.replaceChildren(new Option('Choose…',''));
 for(const s of initial?Object.keys(packet.scenes):item.choices)select.add(new Option(title(s),s));
 for(const s of initial?['Unclear']:['Both','Neither','Unclear'])select.add(new Option(s,s));
 next.disabled=true;next.textContent=step===2*n-1?'Finish review':'Record and continue';
}
select.onchange=()=>{next.disabled=!select.value};
next.onclick=()=>{
 if(!select.value)return;
 answers[step%n][step<n?'opening':'judgement']=select.value;
 if(++step<2*n){show();window.scrollTo(0,0);return}
 document.querySelector('main').replaceChildren('Review complete. ',next);
 next.textContent='Download answers';next.onclick=()=>{
 const link=document.createElement('a');link.download='sherlock-review-'+packet.id+'.json';
 link.href=URL.createObjectURL(new Blob([JSON.stringify({id:packet.id,answers})],{type:'application/json'}));
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
 };
};
show();
</script></html>"""


def page(packet):
    return PAGE.replace("__PACKET__", json.dumps(packet).replace("<", "\\u003c"))


def main():
    os.umask(0o077)
    base, _ = ta.score(ta.a.BASE)
    titles = {r.scene: r.scene_title for r in ta.a.c.film_rows()}
    packet, key = sample(base, ta.a.sessions(), titles)
    dest = ta.a.ROOT / "pilot"
    dest.mkdir(exist_ok=False)
    ta.ac.write_new(dest / "key.json", key)
    (dest / "index.html").write_text(page(packet), encoding="utf-8")
    print(len(packet["items"]), "items", len(titles), "scenes", packet["id"])


if __name__ == "__main__":
    main()
