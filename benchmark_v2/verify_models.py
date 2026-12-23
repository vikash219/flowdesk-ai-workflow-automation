"""Independently check aggregate metrics against saved row results, no model needed."""
import json, math, statistics, sys
from pathlib import Path
def close(a,b):assert math.isclose(a,b,abs_tol=1e-9), (a,b)
def verify(d):
    rows=d['rows']; assert len(rows)==d['sample'];assert len({r['id'] for r in rows})==len(rows)
    assert d['model']['sha256'] in {'74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db','6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'}
    close(d['median_seconds'],statistics.median(r['seconds'] for r in rows))
    assert all(r['seconds']>=0 for r in rows)
    if 'llm' in d:
        for field in ('baseline','llm'):
            m=d[field];close(m['accuracy'],statistics.mean(r[field]==r['gold'] for r in rows))
            f=[]
            for label,v in m['per_class'].items():
                tp=sum(r['gold']==label and r[field]==label for r in rows)
                fp=sum(r['gold']!=label and r[field]==label for r in rows)
                fn=sum(r['gold']==label and r[field]!=label for r in rows)
                precision=tp/(tp+fp) if tp+fp else 0;recall=tp/(tp+fn) if tp+fn else 0
                score=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0
                close(v['precision'],precision);close(v['recall'],recall);close(v['f1'],score);assert v['support']==tp+fn
                f.append(score)
            close(m['macro_f1'],statistics.mean(f))
    else:
        for key,field in [('exact_match','exact_match'),('mean_token_f1','token_f1'),('source_exact_rate','literal_source'),('gated_exact_match','gated_exact'),('gated_mean_f1','gated_f1'),('gold_context_hit_rate','gold_context_hit')]:
            close(d[key],statistics.mean(r[field] for r in rows))
    print(d['task'], 'verified row aggregates:',len(rows))
if __name__=='__main__':
    for path in sys.argv[1:]:verify(json.loads(Path(path).read_text()))
