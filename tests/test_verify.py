from types import SimpleNamespace
import pytest
from qr.verify import verify_citations
class Index:
    def get(self,eid): return SimpleNamespace(text='RAM 96 GB',source_file='a',location='row 1',extraction_method='table',metadata={})
def test_valid():
    assert verify_citations(Index(),[{'evidence_id':'e','quote':'96 GB'}],{'e':'RAM 96 GB'})[0]['location']=='row 1'
@pytest.mark.parametrize('quote,observed',[('99 GB',{'e':'RAM 96 GB'}),('96 GB',{}),('96 GB',{'e':'RAM'}),('',{'e':'RAM 96 GB'})])
def test_invalid(quote,observed):
    with pytest.raises(ValueError): verify_citations(Index(),[{'evidence_id':'e','quote':quote}],observed)
