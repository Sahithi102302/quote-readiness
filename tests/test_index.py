import json
import sqlite3
import pytest
from qr.index import build_index, EvidenceIndex
from qr.schemas import EvidenceBlock

@pytest.fixture
def store(tmp_path):
    blocks=[]
    for sol,source,loc,text,method,meta in [
        ('A','A/attachments/BOM.xlsx',"'BoM'!A13:E13",'A13: 1.10 | B13: IOSXE-CTRL-MODE | E13: 4','spreadsheet',{'sheet_name':'BoM','sheet_state':'visible'}),
        ('A','A/notice.json','/responseDeadline','2026-09-11','json_field',{}),
        ('B','B/attachments/Amendment.pdf','Page 1','This amendment cancels the solicitation.','native_text',{}),
        ('B','B/attachments/BOM.xlsx',"'List'!A1:A1",'IOSXE-CTRL-MODE-X','spreadsheet',{'sheet_name':'List','sheet_state':'hidden'})]:
        blocks.append(EvidenceBlock.create(solicitation_id=sol,source_file=source,source_type=source.rsplit('.',1)[1],location=loc,text=text,extraction_method=method,metadata=meta))
    path=tmp_path/'evidence.jsonl'; path.write_text('\n'.join(b.model_dump_json() for b in blocks),encoding='utf-8')
    db=tmp_path/'index.sqlite3'; result=build_index(path,db)
    return EvidenceIndex(db),blocks,path,db,result

def test_count(store): assert store[4]['indexed']==4

def test_exact_identifier(store): assert store[0].search('IOSXE-CTRL-MODE')[0].evidence_id==store[1][0].evidence_id

def test_line_number(store): assert store[0].search('1.10')[0].evidence_id==store[1][0].evidence_id

def test_stemming(store): assert store[0].search('cancel')[0].solicitation_id=='B'

def test_json_key(store): assert store[0].search('response deadline')[0].location=='/responseDeadline'

def test_scope(store): assert all(b.solicitation_id=='B' for b in store[0].search('IOSXE-CTRL-MODE',solicitation='B'))

def test_source(store): assert len(store[0].search('IOSXE',source='A/attachments/BOM.xlsx'))==1

def test_get(store): assert store[0].get(store[1][0].evidence_id)==store[1][0]

def test_missing(store): assert store[0].get('unknown') is None

def test_documents(store): assert len(store[0].list_documents('A'))==2

def test_hidden_sheet(store): assert store[0].list_worksheets('B')[0]['sheet_state']=='hidden'

def test_read(store): assert store[0].read_document('A/notice.json')[0].location=='/responseDeadline'

def test_pagination(store): assert store[0].read_document('A/notice.json',offset=1)==[]

def test_limit(store): assert len(store[0].search('IOSXE',limit=1))==1

def test_bad_limit(store):
    with pytest.raises(ValueError): store[0].search('IOSXE',limit=21)

def test_query_safety(store): store[0].search('" OR * ( ) -- DROP TABLE evidence'); assert len(store[0].list_documents())==4

def test_no_match(store): assert store[0].search('zzzzunmatched')==[]

def test_atomic_failure(store):
    idx,blocks,path,db,_=store
    path.write_text('\n'.join([blocks[0].model_dump_json()]*2),encoding='utf-8')
    with pytest.raises(sqlite3.IntegrityError): build_index(path,db)
    assert len(idx.list_documents())==4

def test_empty_query(store):
    with pytest.raises(ValueError): store[0].search(' ')
