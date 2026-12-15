"""Development retrieval checks; not held-out answer accuracy."""
import json
import time
from pathlib import Path
from qr.config import load_settings
from qr.index import EvidenceIndex

# Gold evidence predicates are evaluation-only; never imported by retrieval.
CASES=[
 ('Coast Guard RAM','RAM memory 96 GB','70Z02326Q72130001',['96'], 'Statement of Requirements.docx'),
 ('Coast Guard storage','storage 4 TB','70Z02326Q72130001',['4','TB'],'Statement of Requirements.docx'),
 ('Cisco exact part','IOSXE-CTRL-MODE','7571TE26Q00072',['IOSXE-CTRL-MODE','1.10'],'BOM.xlsx'),
 ('Teleradiology CT','CT Exams','36C26226Q1184',['15173'],'Draft Cost Worksheet'),
 ('Teleradiology total','53603','36C26226Q1184',['53603','SUM(C6:C15)'],'Draft Cost Worksheet'),
 ('Cancellation','cancel solicitation entirety','36C25626Q1283',['cancel the solicitation in its entirety'],'RFQ Cancellation.pdf'),
 ('Offutt scanned item','Spectrum Analyzer 0001 1 Lot','FA460026Q0077',['0001','1 Lot'],'Combined Synopsis'),
 ('Dell warranty','717-8576','140A2326Q0259',['717-8576'],'Characteristics'),
]

def main():
    idx=EvidenceIndex(load_settings().index_path); results=[]
    for name,query,sol,terms,filename in CASES:
        start=time.perf_counter(); hits=idx.search(query,solicitation=sol,limit=10); elapsed=time.perf_counter()-start
        rank=next((i for i,b in enumerate(hits,1) if filename.lower() in b.source_file.lower() and all(t.lower() in b.text.lower() for t in terms)),None)
        results.append({'case':name,'query':query,'solicitation':sol,'rank':rank,'elapsed_ms':round(elapsed*1000,3),'hits':[{'evidence_id':b.evidence_id,'source_file':b.source_file,'location':b.location} for b in hits]})
        print(f'{name}: '+(f'HIT rank {rank}' if rank else 'MISS'))
    n=len(results); report={'cases':results,'hit_at_5':sum(r['rank'] is not None and r['rank']<=5 for r in results)/n,'hit_at_10':sum(r['rank'] is not None for r in results)/n,'mrr_at_10':sum(1/r['rank'] if r['rank'] else 0 for r in results)/n,'mean_latency_ms':sum(r['elapsed_ms'] for r in results)/n,'limitation':'Development checks with known evidence; not held-out QA or citation accuracy.'}
    out=Path(__file__).resolve().parent/'retrieval_results.json'; out.write_text(json.dumps(report,indent=2),encoding='utf-8'); print(json.dumps({k:v for k,v in report.items() if k!='cases'},indent=2)); print(out)

if __name__=='__main__': main()
