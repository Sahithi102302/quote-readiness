"""Development smoke checks; raw results, not held-out accuracy."""
import json
from pathlib import Path
from qr.agent import investigate
from qr.config import load_settings
from qr.index import EvidenceIndex
from qr.llm import LocalLLM

def main():
    s=load_settings(); idx=EvidenceIndex(s.index_path); llm=LocalLLM(s)
    cases=[('70Z02326Q72130001','What is the minimum RAM capacity?','96'),('36C25626Q1283','What happened to this solicitation in amendment 0001?','cancel'),('FA460026Q0077','What is the amended quote submission deadline?','18')]
    results=[]
    for sid,q,expected in cases:
        r=investigate(idx,llm,s,q,sid); passed=r['status']=='answered' and expected in r['answer'].lower() and bool(r['citations'])
        results.append({'question':q,'solicitation':sid,'smoke_pass':passed,'result':r}); print(sid,passed,r['status'],r['elapsed_seconds'],flush=True)
    path=Path('benchmarks/agent_results.json'); path.write_text(json.dumps(results,indent=2,ensure_ascii=True),encoding='utf-8'); print(path)
if __name__=='__main__': main()
