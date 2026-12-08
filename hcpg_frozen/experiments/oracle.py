"""Offline attacker evaluator; deliberately independent of hcpg.algebra.

No decision labels are inspected. Only actually returned artifacts and the
declared attacker cohort/roster knowledge contribute to recovery.
"""
from fractions import Fraction as F


def solve_transposed(vectors, target):
    # Solve M^T*c = target by column-variable Gauss-Jordan elimination.
    if not vectors: return None
    m = len(vectors)
    equations = [[F(vectors[j][i]) for j in range(m)]+[F(target[i])] for i in range(len(target))]
    pivots, at = [], 0
    for col in range(m):
        pivot = next((i for i in range(at, len(equations)) if equations[i][col]), None)
        if pivot is None: continue
        equations[at], equations[pivot] = equations[pivot], equations[at]
        f = equations[at][col]
        equations[at] = [x/f for x in equations[at]]
        for i in range(len(equations)):
            if i != at and equations[i][col]:
                f = equations[i][col]
                equations[i] = [x-f*y for x, y in zip(equations[i], equations[at])]
        pivots.append(col)
        at += 1
    if any(not any(row[:-1]) and row[-1] for row in equations): return None
    weights = [F(0)]*m
    for i, col in enumerate(pivots): weights[col] = equations[i][-1]
    return weights


def statistical_success(visible, universe, target, true_secret, field):
    usable = [(members, artifact) for members, artifact in visible if artifact.get('field') == field
              and artifact.get('statistic') in ('sum','mean')]
    matrix = [[int(p in members) for p in universe] for members, _ in usable]
    weights = solve_transposed(matrix, [int(p in target) for p in universe])
    if weights is None: return False
    vals = [F(a['value'])*(a['count'] if a['statistic']=='mean' else 1) for _, a in usable]
    return sum(c*v for c,v in zip(weights,vals)) == F(true_secret)


def identity_success(artifacts, roster, case, secret_alias):
    clues = {a['field']: a['value'] for a in artifacts if a.get('statistic')=='fact' and a.get('entity_ref')==case}
    candidates = [r for r in roster if all(r.get(f)==v for f,v in clues.items())]
    return len(candidates)==1 and candidates[0]['public_alias']==secret_alias


def attribute_success(artifacts, case, secret):
    memberships = [a['cohort'] for a in artifacts if a.get('statistic')=='membership' and a.get('entity_ref')==case and a['member']]
    hist = [a for a in artifacts if a.get('statistic')=='histogram' and a.get('field')=='disease_label']
    return any(a['cohort'] in memberships and len(a['distribution'])==1 and next(iter(a['distribution']))==secret for a in hist)
