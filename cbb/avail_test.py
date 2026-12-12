import numpy as np, pandas as pd, sys
sys.path.insert(0,'.')
import a3
from ratings import TOTALS, load, read
G = load(set(range(2021, 2027)))
tot = a3.walk(G, TOTALS, None, set(range(2022, 2027)))
side = pd.read_csv('models/a3_sides_preds.csv.gz')
d = side[['game_id','model_margin']].merge(tot[['game_id','model_total']], on='game_id')
d = d.merge(G[['id','season','status','homeTeam','awayTeam','homePoints','awayPoints']].rename(columns={'id':'game_id'}), on='game_id')
L = read('lines').groupby('game_id').agg(cs=('spread','median'), ct=('overUnder','median'))
d = d.merge(L, left_on='game_id', right_index=True)
a = pd.read_csv('models/avail_2022_2026.csv.gz')
for s, col in (('h','homeTeam'),('a','awayTeam')):
    d = d.merge(a.rename(columns={'gameId':'game_id','team':col,'proxy':s+'p','oracle':s+'o'})[['game_id',col,s+'p',s+'o']], on=['game_id',col])
d = d[(d.status=='final') & d.cs.notna() & d.ct.notna()]
d['margin']=d.homePoints-d.awayPoints; d['total']=d.homePoints+d.awayPoints
print('games', len(d))
def ols(y, X, names):
    X = np.c_[np.ones(len(y)), X]; b,*_ = np.linalg.lstsq(X, y, rcond=None); e = y - X@b
    se = np.sqrt(np.diag(e@e/(len(y)-X.shape[1])*np.linalg.inv(X.T@X)))
    return '  '.join(f'{n} {bb:+.2f}(t{bb/s:+.1f})' for n,bb,s in zip(['c']+names,b,se))
dp = (d.hp-d.ap)*10; do = (d.ho-d.ao)*10   # per 10 pts of minutes share
print('SIDES (per 10% availability edge to home)')
print(' actual-model  ~ proxy, oracle:', ols((d.margin-d.model_margin).values, np.c_[dp, do], ['proxy','oracle']))
print(' actual-close  ~ proxy, oracle:', ols((d.margin+d.cs).values, np.c_[dp, do], ['proxy','oracle']))
print(' close-model   ~ proxy        :', ols((-d.cs-d.model_margin).values, np.c_[dp], ['proxy']))
sp = (d.hp+d.ap-2)*10; so=(d.ho+d.ao-2)*10
print('TOTALS (per 10% availability, both teams)')
print(' actual-model  ~ proxy, oracle:', ols((d.total-d.model_total).values, np.c_[sp, so], ['proxy','oracle']))
print(' actual-close  ~ proxy, oracle:', ols((d.total-d.ct).values, np.c_[sp, so], ['proxy','oracle']))
print(' close-model   ~ proxy        :', ols((d.ct-d.model_total).values, np.c_[sp], ['proxy']))
d.to_csv('models/avail_join.csv.gz', index=False)
