from finsec.domain.types import digest

def materials_digest(case):
    if not case.analysis or not case.selection or case.selection.status!='confirmed': return None
    return digest(dict(analysis_digest=case.analysis.analysis_digest,confirmed_ids=case.selection.confirmed_tx_ids,scope='selection',title=case.title,description=case.description))
