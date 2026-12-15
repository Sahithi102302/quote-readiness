import pytest
from qr.tools import InvestigationTools,definitions
@pytest.mark.parametrize('name,args',[('shell',{}),('search_evidence',{'query':'x','limit':99}),('search_evidence',{'query':'x','solicitation':'other'}),('read_document',{'source':'../secret'}),('get_evidence',{'evidence_id':'unknown'}),('list_documents',{'extra':1})])
def test_rejected(name,args):
    with pytest.raises(ValueError): InvestigationTools(None,'scope').execute(name,args)
def test_definitions():
    assert len(definitions())==6
