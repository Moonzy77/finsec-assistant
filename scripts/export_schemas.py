"""Export schemas and actual public signatures from the application."""
import inspect,json
from pathlib import Path
from finsec.domain import transactions,findings,cases,conclusions
from finsec.application.service import CaseService
ROOT=Path(__file__).resolve().parents[1]

def main():
    out=ROOT/'docs/schemas';out.mkdir(parents=True,exist_ok=True)
    models=[transactions.SourceRow,transactions.Transaction,transactions.Dataset,transactions.GeneratorManifest,findings.RuleSpec,findings.Fact,findings.Finding,findings.RuleRun,findings.AnalysisResult,cases.Selection,cases.GraphData,cases.ParticipantCard,cases.CaseViews,cases.ViewFilters,cases.Case,conclusions.ConclusionState]
    for cls in models:(out/(cls.__name__+'.json')).write_text(json.dumps(cls.model_json_schema(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    signatures={name:str(inspect.signature(fn)) for name,fn in inspect.getmembers(CaseService,inspect.isfunction) if not name.startswith('_')}
    (out/'CaseService_signatures.json').write_text(json.dumps(signatures,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
