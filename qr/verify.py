"""Verify citation identity and quotation, not semantic entailment."""
import re

def normalize(text):
    return re.sub(r'\s+', ' ', text).strip()

def verify_citations(index, citations, observed):
    verified = []
    if not isinstance(citations, list) or not citations:
        raise ValueError('At least one citation is required')
    for c in citations:
        if not isinstance(c, dict) or set(c) != {'evidence_id', 'quote'}:
            raise ValueError('Invalid citation shape')
        eid, quote = c['evidence_id'], c['quote']
        if not isinstance(eid, str) or eid not in observed:
            raise ValueError('Evidence was not observed in this investigation')
        if not isinstance(quote, str) or not normalize(quote):
            raise ValueError('Empty quote')
        block = index.get(eid)
        if block is None or normalize(quote) not in normalize(block.text):
            raise ValueError('Quote not found in evidence')
        if normalize(quote) not in normalize(observed[eid]):
            raise ValueError('Quote not present in delivered observation')
        verified.append(dict(evidence_id=eid, quote=quote, source_file=block.source_file,
                             location=block.location, extraction_method=block.extraction_method,
                             requires_review=block.metadata.get('requires_review', False)))
    return verified
