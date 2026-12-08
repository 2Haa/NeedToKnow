"""Exact row-space analysis. This module never reads oracle answers or values."""
from fractions import Fraction as F
from itertools import combinations


class BudgetExceeded(Exception):
    pass


class RowSpace:
    def __init__(self, rows):
        self.basis = {}
        n = len(rows)
        for i, row in enumerate(rows):
            v = list(map(F, row))
            weights = [F(int(i == j)) for j in range(n)]
            for p, (b, w) in sorted(self.basis.items()):
                f = v[p]
                if f:
                    v = [x - f*y for x, y in zip(v, b)]
                    weights = [x - f*y for x, y in zip(weights, w)]
            p = next((j for j, x in enumerate(v) if x), None)
            if p is not None:
                f = v[p]
                self.basis[p] = ([x/f for x in v], [x/f for x in weights])

    def syndrome(self, target):
        """Canonical quotient-space residual: zero iff target is in row space."""
        v = list(map(F, target))
        for p, (b, _) in sorted(self.basis.items()):
            factor = v[p]
            if factor:
                v = [x-factor*y for x, y in zip(v, b)]
        return tuple(x for j, x in enumerate(v) if j not in self.basis)

    def witness(self, target):
        v = list(map(F, target))
        n = len(next(iter(self.basis.values()))[1]) if self.basis else 0
        w = [F(0)] * n
        for p, (b, bw) in sorted(self.basis.items()):
            f = v[p]
            if f:
                v = [x-f*y for x, y in zip(v, b)]
                w = [x+f*y for x, y in zip(w, bw)]
        return w if not any(v) else None


def recoverable(sets, universe, protected, k=5, max_rows=64, max_targets=4096):
    """Return trusted certificate, or None. No enumeration of patient subsets.

    Columns are atoms of the Boolean algebra induced by the actual query sets.
    A target splitting an atom cannot be in the row space (identical columns).
    Checks configured targets, small atoms, pairwise differences/intersections.
    Unknown unions are checked by a bounded quotient-space search (k<=5).
    """
    sets = list(dict.fromkeys(map(frozenset, sets)))
    if len(sets) > max_rows:
        raise BudgetExceeded()
    # Bound membership scan before constructing signatures. A limit is UNKNOWN,
    # never an allowance. Cost is number of membership comparisons.
    if len(universe)*len(sets) > 2_000_000:
        raise BudgetExceeded('MEMBERSHIP_SCAN_BUDGET')
    atoms = {}
    for person in universe:
        signature = tuple(int(person in s) for s in sets)
        atoms.setdefault(signature, set()).add(person)
    # A recoverable indicator must contain whole atoms. If all atoms already
    # have k members, no protected small target can be represented at all.
    if all(len(atom) >= k for atom in atoms.values()):
        return None
    # If the later search budget is provably insufficient even at the largest
    # possible rank, avoid pairwise set scans and Fraction row reduction.
    small = sum(len(a) < k for a in atoms.values())
    pairs = small*(small-1)//2
    min_dimension = max(0,len(atoms)-len(sets))
    if pairs > 8192 or pairs*min_dimension > 250000:
        raise BudgetExceeded('EARLY_SEARCH_BUDGET')
    targets = set(map(frozenset, protected))
    targets.update(frozenset(a) for a in atoms.values() if 0 < len(a) < k)
    for a, b in combinations(sets, 2):
        for s in (a-b, b-a, a & b, a ^ b):
            if 0 < len(s) < k:
                targets.add(s)
    if len(targets) > max_targets:
        raise BudgetExceeded()
    signatures = list(atoms)
    space = RowSpace([[s[i] for s in signatures] for i in range(len(sets))])
    for target in sorted(targets, key=lambda s: (len(s), sorted(s))):
        if not 0 < len(target) < k:
            continue
        vector = []
        for sig in signatures:
            atom = atoms[sig]
            overlap = atom & target
            if overlap and overlap != atom:
                break
            vector.append(int(bool(overlap)))
        else:
            w = space.witness(vector)
            if w is not None:
                return {"target": target, "coefficients": w, "sets": sets}
    return _small_unions(space, signatures, atoms, sets, k)


def _small_unions(space, signatures, atoms, sets, k, max_pairs=8192, max_cells=250000):
    """Complete for all unknown 0/1 targets of 1..4 patients if budget passes.

    Any recoverable indicator must be a union of whole membership atoms.
    Map each atom indicator into Q^d / row(M). A union is recoverable exactly
    when its syndromes sum to zero. For k<=5, a meet-in-the-middle search over
    singleton/pair sums covers every possible union without enumerating patient
    subsets. Large atoms are ineligible by weight. Budget exhaustion is UNKNOWN.
    """
    if k > 5:
        raise BudgetExceeded('UNKNOWN_TARGET_THRESHOLD_UNSUPPORTED')
    eligible = [(j, frozenset(atoms[s])) for j, s in enumerate(signatures) if len(atoms[s]) < k]
    count = len(eligible)
    dimension = len(signatures)-len(space.basis)
    pair_count = count*(count-1)//2
    if pair_count > max_pairs or pair_count*dimension > max_cells:
        raise BudgetExceeded('UNKNOWN_TARGET_SEARCH_BUDGET')
    syndromes = []
    singles = {}
    for index, (j, atom) in enumerate(eligible):
        residual = space.syndrome([int(i == j) for i in range(len(signatures))])
        syndromes.append(residual)
        singles.setdefault(residual, []).append((frozenset((index,)), len(atom)))

    def certificate(indices):
        target = frozenset().union(*(eligible[i][1] for i in indices))
        vector = [int(bool(target & atoms[sig])) for sig in signatures]
        witness = space.witness(vector)
        assert witness is not None  # independently verifiable trusted certificate
        return {'target': target, 'coefficients': witness, 'sets': sets}

    pairs = {}
    checks = 0
    for a, b in combinations(range(count), 2):
        size = len(eligible[a][1])+len(eligible[b][1])
        if size >= k: continue
        residual = tuple(x+y for x, y in zip(syndromes[a], syndromes[b]))
        indices = frozenset((a,b))
        if not any(residual): return certificate(indices)
        opposite = tuple(-x for x in residual)
        # 3-atom targets: pair + singleton. 4-atom targets: two disjoint pairs.
        for group in (singles.get(opposite, ()), pairs.get(opposite, ())):
            for other, weight in group:
                checks += 1
                if checks > 200000: raise BudgetExceeded('UNKNOWN_TARGET_MATCH_BUDGET')
                if size+weight < k and indices.isdisjoint(other):
                    return certificate(indices | other)
        pairs.setdefault(residual, []).append((indices, size))
    return None


def legacy_risk(current, previous, k=5):
    """Faithful set-rule port of 2.1 RiskLedger.evaluate (not legacy app/RBAC)."""
    def difference(a, b):
        return (a > b and len(a-b) < k) or (b > a and len(b-a) < k)
    if any(difference(current, old) for old in previous):
        return True
    for a, b in combinations(previous, 2):
        if a.isdisjoint(b) and difference(current, a | b):
            return True
        if current.isdisjoint(a) and difference(current | a, b):
            return True
        if current.isdisjoint(b) and difference(current | b, a):
            return True
    return False
