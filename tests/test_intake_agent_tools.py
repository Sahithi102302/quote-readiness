"""Tests for structured agent tool execution and argument normalization."""
import json
import pytest
from qr.schemas import EvidenceBlock
from qr.intake_tools import FieldRecorder
from qr.intake_agent_tools import IntakeInvestigationTools, intake_definitions, normalize_field_value

class FakeIndex:
    def __init__(self):
        self.block = EvidenceBlock.create(solicitation_id='synthetic', source_file='synthetic/notice.json', source_type='json', location='/title', text='Synthetic equipment', extraction_method='json_field')
    def get(self, evidence_id):
        return self.block if evidence_id == self.block.evidence_id else None
    def list_documents(self, solicitation=None):
        return [{'solicitation_id':'synthetic','source_file':self.block.source_file,'blocks':1}]
    def search(self, *args, **kwargs):
        return [self.block]

def setup_tools(allowed_fields=None):
    index = FakeIndex()
    recorder = FieldRecorder(index, 'synthetic')
    return index, recorder, IntakeInvestigationTools(index, recorder, allowed_fields)

def observe_title(tools):
    items = tools.execute('search_evidence', {'query':'equipment'})
    tools.observe(items)
    return items

def citation(index):
    return {'evidence_id':index.block.evidence_id,'quote':index.block.text}

def test_tool_registry():

    names = {
        item["function"]["name"]
        for item in intake_definitions()
    }

    expected = {
        "search_evidence",
        "list_documents",
        "list_worksheets",
        "read_document",
        "get_evidence",
        "record_field",
        "inspect_intake",
        "finish_intake",
        "inspect_worksheet",
        "extract_line_items",
    }

    assert names == expected
    assert "finish" not in names

def test_record_observed_field():
    i,r,t = setup_tools(); observe_title(t)
    assert t.execute('record_field', {'name':'title','value':i.block.text,'citations':[citation(i)]})['recorded']
    assert r.sheet.fields['title'].value == i.block.text

def test_unobserved_citation_rejected():
    i,r,t = setup_tools()
    with pytest.raises(ValueError):
        t.execute('record_field', {'name':'title','value':i.block.text,'citations':[citation(i)]})

def test_retrieval_not_automatically_observed():
    i,r,t = setup_tools(); t.execute('search_evidence', {'query':'equipment'})
    assert t.observed == {}

def test_unknown_tool_rejected():
    i,r,t = setup_tools()
    with pytest.raises(ValueError): t.execute('shell', {})

def test_group_scope_rejected():
    i,r,t = setup_tools(['title'])
    with pytest.raises(ValueError, match='outside investigation group'):
        t.execute('record_field', {'name':'agency','value':'Synthetic agency'})

def test_inspect_intake():
    i,r,t = setup_tools(); result = t.execute('inspect_intake', {'fields':['title']})
    assert result['title']['value'] is None
    assert result['title']['status'] == 'unverified'

def test_missing_field_with_inspection():
    i,r,t = setup_tools(); observe_title(t)
    result = t.execute('record_field', {'name':'size_standard','value':None,'status':'not_found','reason':'Not located in inspected evidence'})
    assert result['status'] == 'not_found'
    assert r.sheet.fields['size_standard'].inspected_sources == [i.block.source_file]

def test_missing_without_inspection_rejected():
    i,r,t = setup_tools()
    with pytest.raises(ValueError):
        t.execute('record_field', {'name':'size_standard','value':None,'status':'not_found','reason':'Not found'})

def test_finish_preserves_state():
    i,r,t = setup_tools(); result = t.execute('finish_intake', {'reason':'Investigation complete'})
    assert t.finished and result['finished']
    assert len(r.sheet.fields) == 24
    assert result['summary']['all_fields_investigated'] is False

def test_finished_agent_rejects_more_calls():
    i,r,t = setup_tools(); t.execute('finish_intake', {'reason':'Finished'})
    with pytest.raises(ValueError): t.execute('search_evidence', {'query':'equipment'})

def test_amendment_resolution_guard():
    i,r,t = setup_tools()
    with pytest.raises(ValueError, match='dedicated resolution stage'):
        t.execute('record_field', {'name':'naics_code','value':'334511','status':'resolved_by_amendment','reason':'Later amendment'})

def test_nested_line_item_citations():
    i,r,t = setup_tools(); observe_title(t); c = citation(i)
    result = t.execute('record_field', {'name':'line_items','value':[{'line_number':'0001','description':i.block.text,'quantity':None,'citations':[c]}],'citations':[c]})
    assert result['recorded']
    item = r.sheet.fields['line_items'].value[0]
    assert item['line_number'] == '0001' and item['quantity'] is None
    assert item['sources'][0]['evidence_id'] == i.block.evidence_id

def test_nested_line_item_without_citations():
    i,r,t = setup_tools(); observe_title(t)
    with pytest.raises(ValueError, match='Each row requires'):
        t.execute('record_field', {'name':'line_items','value':[{'line_number':'0001','description':i.block.text}],'citations':[citation(i)]})

DEADLINE = {'datetime':'2026-08-18T11:00:00-05:00','timezone':'America/Chicago'}

def test_normalize_serialized_deadline():
    assert normalize_field_value('response_deadline', json.dumps(DEADLINE)) == DEADLINE

def test_normalize_existing_object():
    assert normalize_field_value('response_deadline', DEADLINE) == DEADLINE

def test_normalize_serialized_list():
    assert normalize_field_value('required_submission_documents', '["Pricing worksheet", "Technical proposal"]') == ['Pricing worksheet','Technical proposal']

def test_preserve_naics_string():
    assert normalize_field_value('naics_code','334511') == '334511'

def test_preserve_null():
    assert normalize_field_value('questions_deadline',None) is None

def test_reject_plain_deadline_string():
    with pytest.raises(ValueError): normalize_field_value('response_deadline', DEADLINE['datetime'])

def test_reject_incorrect_structured_type():
    with pytest.raises(ValueError): normalize_field_value('response_deadline','["2026-08-18"]')

def test_reject_malformed_json():
    with pytest.raises(ValueError): normalize_field_value('amendments','[{"identifier":')

def test_record_serialized_deadline_end_to_end():
    i,r,t = setup_tools()
    i.block = EvidenceBlock.create(solicitation_id='synthetic',source_file='synthetic/notice.json',source_type='json',location='/deadline',text='2026-08-18T11:00:00-05:00 America/Chicago',extraction_method='json_field')
    observe_title(t)
    result = t.execute('record_field', {'name':'response_deadline','value':json.dumps(DEADLINE),'citations':[citation(i)]})
    assert result['recorded'] and result['status'] == 'confirmed'
    assert r.sheet.fields['response_deadline'].value == DEADLINE


from qr.intake_agent_tools import collect_field_citations


def test_collect_nested_citations():

    citation = {
        "evidence_id": "ev_test",
        "quote": "Synthetic evidence",
    }

    value = [{
        "identifier": "0001",
        "citations": [citation],
    }]

    result = collect_field_citations(
        "amendments",
        value,
        [],
    )

    assert result == [citation]


def test_collect_citations_deduplicates():

    citation = {
        "evidence_id": "ev_test",
        "quote": "Synthetic evidence",
    }

    value = [
        {"citations": [citation]},
        {"citations": [citation]},
    ]

    result = collect_field_citations(
        "line_items",
        value,
        [citation],
    )

    assert result == [citation]


def test_record_line_item_with_nested_citations_only():

    index, recorder, tools = setup_tools()

    observe_title(tools)

    citation = {
        "evidence_id": index.block.evidence_id,
        "quote": "Synthetic equipment",
    }

    result = tools.execute(
        "record_field",
        {
            "name": "line_items",
            "value": [{
                "line_number": "0001",
                "description": "Synthetic equipment",
                "quantity": None,
                "citations": [citation],
            }],
        },
    )

    assert result["recorded"] is True

    entry = recorder.sheet.fields["line_items"]

    assert len(entry.sources) == 1

    assert entry.sources[0].evidence_id == (
        index.block.evidence_id
    )

    assert entry.value[0]["sources"][0][
        "evidence_id"
    ] == index.block.evidence_id


def test_aggregated_unobserved_citation_rejected():

    index, recorder, tools = setup_tools()

    citation = {
        "evidence_id": index.block.evidence_id,
        "quote": "Synthetic equipment",
    }

    with pytest.raises(ValueError):

        tools.execute(
            "record_field",
            {
                "name": "line_items",
                "value": [{
                    "line_number": "0001",
                    "description": "Synthetic equipment",
                    "citations": [citation],
                }],
            },
        )

    assert recorder.sheet.fields[
        "line_items"
    ].value is None
