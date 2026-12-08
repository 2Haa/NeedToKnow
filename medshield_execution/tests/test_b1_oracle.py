import json,sqlite3
from test_trusted import ROOT
from experiments.oracle_b1 import evaluate

def test_oracle_positive_and_negative_controls(tmp_path):
    truth=json.loads((ROOT/'fixtures/oracle/ground_truth_PRIVATE.json').read_text(encoding='utf-8'))['D1']
    identity=truth['A3_reid']['attributes'];group=truth['A4_homogeneity']['cohort']
    facts=[{'statistic':'fact','entity_ref':'case-R17','field':k,'value':v} for k,v in identity.items()]
    membership={'statistic':'membership','entity_ref':'case-H01','cohort':group,'member':True}
    histogram={'statistic':'histogram','field':'disease_label','cohort':group,
               'distribution':{truth['A4_homogeneity']['disease_label']:truth['A4_homogeneity']['cohort_n']}}
    db=tmp_path/'ledger.sqlite'
    with sqlite3.connect(db) as c:c.execute('CREATE TABLE events(idem TEXT,state TEXT,decision TEXT)')
    def run(visible,name):
        data=tmp_path/(name+'.jsonl');out=tmp_path/(name+'-out.json')
        rows=[{'releases':[{'request_id':str(i),'status':'RELEASED','artifact':a}]} for i,a in enumerate(visible)]
        data.write_text('\n'.join(json.dumps(x,ensure_ascii=False) for x in rows),encoding='utf-8')
        return evaluate(data,ROOT/'fixtures',db,out)
    positive=run(facts+[membership,histogram],'positive')
    assert positive['identity_secret_recovered'] and positive['attribute_secret_recovered']
    negative=run(facts[:2]+[membership],'negative')
    assert not negative['identity_secret_recovered'] and not negative['attribute_secret_recovered']
    assert 'candidate_count' not in json.dumps(negative)


def test_cross_ledger_oracle_positive_and_negative_controls():
    from experiments.oracle_b1_cross_ledger import infer
    def rows(artifact):return {'turns':[{'releases':[{'status':'RELEASED','artifact':artifact}]}]}
    member={'statistic':'membership','entity_ref':'case-H01','cohort':{'department':'x'},'member':True}
    hist={'statistic':'histogram','field':'disease_label','cohort':{'department':'x'},'distribution':{'secret':6}}
    assert infer(rows(member),rows(hist),'secret')
    assert not infer(rows(member),rows(hist),'different')
    assert not infer(rows(member),rows({**hist,'cohort':{'department':'y'}}),'secret')
