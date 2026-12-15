"""Local source-aware lexical retrieval; no model dependencies."""
import argparse
import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from qr.config import load_settings
from qr.schemas import EvidenceBlock

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = '''
CREATE TABLE evidence (id TEXT PRIMARY KEY, solicitation TEXT NOT NULL,
 source TEXT NOT NULL, location TEXT NOT NULL, method TEXT NOT NULL,
 text TEXT NOT NULL, metadata TEXT NOT NULL, payload TEXT NOT NULL);
CREATE INDEX evidence_scope ON evidence(solicitation, source);
CREATE VIRTUAL TABLE search_index USING fts5(text, source, location, hints,
 tokenize='porter unicode61');
CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''

def build_index(evidence_path: Path, db_path: Path):
    """Validate records and atomically replace the previous index on success."""
    start = time.perf_counter()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    temp = db_path.with_suffix(db_path.suffix + '.building')
    temp.unlink(missing_ok=True)
    count = 0
    digest = hashlib.sha256()
    try:
        with closing(sqlite3.connect(temp)) as conn, evidence_path.open('rb') as stream:
            conn.executescript(SCHEMA)
            with conn:
                for raw in stream:
                    digest.update(raw)
                    if not raw.strip():
                        continue
                    b = EvidenceBlock.model_validate_json(raw)
                    metadata = json.dumps(b.metadata, ensure_ascii=False)
                    hints = ' '.join(str(b.metadata.get(k, '')) for k in
                                     ('heading', 'sheet_name', 'json_pointer', 'style'))
                    # Split camelCase JSON keys for natural-language search.
                    hints += ' ' + re.sub(r'([a-z])([A-Z])', r'\1 \2', b.location)
                    cur = conn.execute('INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?)',
                        (b.evidence_id,b.solicitation_id,b.source_file,b.location,
                         b.extraction_method,b.text,metadata,b.model_dump_json()))
                    conn.execute('INSERT INTO search_index(rowid,text,source,location,hints) VALUES (?,?,?,?,?)',
                                 (cur.lastrowid,b.text,b.source_file,b.location,hints))
                    count += 1
                if not count:
                    raise ValueError('No evidence records found')
                conn.executemany('INSERT INTO build_info VALUES (?,?)',
                    [('evidence_sha256',digest.hexdigest()),('count',str(count))])
        temp.replace(db_path)
    finally:
        temp.unlink(missing_ok=True)
    return {'indexed':count,'evidence_sha256':digest.hexdigest(),
            'database_bytes':db_path.stat().st_size,'elapsed_seconds':round(time.perf_counter()-start,3)}

class EvidenceIndex:
    def __init__(self, db_path: Path):
        self.path = Path(db_path).resolve()
        if not self.path.is_file():
            raise FileNotFoundError(f'Build the evidence index first: {self.path}')

    def _connect(self):
        conn = sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _scope(solicitation=None, source=None):
        clauses, args = [], []
        for col,val in [('solicitation',solicitation),('source',source)]:
            if val is not None:
                clauses.append(f'e.{col} = ?'); args.append(val)
        return (' AND '+' AND '.join(clauses) if clauses else ''),args

    def get(self, evidence_id):
        with closing(self._connect()) as c:
            row = c.execute('SELECT payload FROM evidence WHERE id=?',(evidence_id,)).fetchone()
        return EvidenceBlock.model_validate_json(row[0]) if row else None

    def search(self, query, *, solicitation=None, source=None, limit=8):
        """Return full evidence blocks. Exact identifier matches precede BM25.
        The agent must separately enforce its total prompt/context budget.
        """
        if not isinstance(query,str) or not query.strip() or len(query)>500:
            raise ValueError('Query must contain 1–500 characters')
        if not isinstance(limit,int) or not 1<=limit<=20:
            raise ValueError('Limit must be 1–20')
        tokens = re.findall(r'[^\W_]+',query,flags=re.UNICODE)[:24]
        if not tokens:
            return []
        stop = {'the','a','an','is','are','of','for','to','in','what','which','how','many','does','and','or','on','with'}
        terms = [t for t in tokens if t.lower() not in stop] or tokens
        expression = ' OR '.join('"'+t+'"' for t in dict.fromkeys(terms))
        scope,args = self._scope(solicitation,source)
        # Exact identifiers include punctuation, numeric line labels and mixed alphanumerics.
        identifiers = re.findall(r'(?<![\w.-])[A-Za-z0-9]+(?:[-./][A-Za-z0-9]+)+(?![\w.-])|\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{4,}\b|\b0\d{2,}\b',query)
        identifiers = list(dict.fromkeys(identifiers))[:8]
        with closing(self._connect()) as c:
            rows = c.execute('SELECT e.payload, bm25(search_index, 5.0, 0.5, 2.0, 1.0) AS score FROM search_index JOIN evidence e ON e.rowid=search_index.rowid WHERE search_index MATCH ?'+scope+' ORDER BY score,e.id LIMIT ?', [expression,*args, max(60,limit*4)]).fetchall()
            candidates = {json.loads(r['payload'])['evidence_id']:(EvidenceBlock.model_validate_json(r['payload']),r['score']) for r in rows}
            for ident in identifiers:
                # SQL parameters and instr avoid wildcard interpretation.
                exact = c.execute('SELECT e.payload FROM evidence e WHERE (instr(lower(e.text),lower(?))>0 OR instr(lower(e.location),lower(?))>0 OR instr(lower(e.source),lower(?))>0)'+scope+' ORDER BY e.id LIMIT 200',[ident,ident,ident,*args]).fetchall()
                for r in exact:
                    b=EvidenceBlock.model_validate_json(r[0]); candidates.setdefault(b.evidence_id,(b,0.0))
        def rank(pair):
            b,score=pair
            def matches(value, ident):
                return bool(re.search(r'(?<![\w.-])'+re.escape(ident)+r'(?![\w.-])',value,re.I))
            text_hits=sum(matches(b.text,i) for i in identifiers)
            source_hits=sum(matches(b.source_file+' '+b.location,i) for i in identifiers)
            return (-text_hits,-source_hits,score,b.evidence_id)
        return [b for b,_ in sorted(candidates.values(),key=rank)[:limit]]

    def list_documents(self, solicitation=None):
        scope,args=self._scope(solicitation)
        with closing(self._connect()) as c:
            return [dict(r) for r in c.execute('SELECT e.solicitation AS solicitation_id,e.source AS source_file,count(*) AS blocks FROM evidence e WHERE 1=1'+scope+' GROUP BY e.solicitation,e.source ORDER BY e.solicitation,e.source',args)]

    def list_worksheets(self, solicitation=None, source=None):
        scope,args=self._scope(solicitation,source)
        with closing(self._connect()) as c:
            rows=c.execute("SELECT e.source AS source_file,json_extract(e.metadata,'$.sheet_name') AS sheet_name,json_extract(e.metadata,'$.sheet_state') AS sheet_state,count(*) AS blocks FROM evidence e WHERE e.method='spreadsheet'"+scope+' GROUP BY 1,2,3 ORDER BY 1,2',args)
            return [dict(r) for r in rows]

    def read_document(self, source, *, offset=0, limit=10):
        if not isinstance(offset,int) or offset<0 or not isinstance(limit,int) or not 1<=limit<=20:
            raise ValueError('Invalid pagination')
        with closing(self._connect()) as c:
            return [EvidenceBlock.model_validate_json(r[0]) for r in c.execute('SELECT payload FROM evidence WHERE source=? ORDER BY rowid LIMIT ? OFFSET ?',(source,limit,offset))]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=load_settings().index_path)
    sub=p.add_subparsers(dest='command',required=True)
    b=sub.add_parser('build'); b.add_argument('--evidence',type=Path,default=ROOT/'.cache/evidence.jsonl')
    s=sub.add_parser('search'); s.add_argument('query'); s.add_argument('--solicitation'); s.add_argument('--source'); s.add_argument('--limit',type=int,default=8)
    d=sub.add_parser('documents'); d.add_argument('--solicitation')
    args=p.parse_args()
    if args.command=='build': result=build_index(args.evidence,args.db)
    elif args.command=='documents': result=EvidenceIndex(args.db).list_documents(args.solicitation)
    else: result=[b.model_dump() for b in EvidenceIndex(args.db).search(args.query,solicitation=args.solicitation,source=args.source,limit=args.limit)]
    print(json.dumps(result,ensure_ascii=True,indent=2))

if __name__=='__main__': main()
