import itertools

CX_CACHE = {}
CU2_CACHE = {}


def letters(k, ctrl_subset, target, tletter):
    w = []
    for q in range(k):
        if q == target:
            w.append(tletter)
        elif q in ctrl_subset:
            w.append("Z")
        else:
            w.append("I")
    return tuple(w)


def subsets(items):
    out = []
    for r in range(len(items) + 1):
        for c in itertools.combinations(items, r):
            out.append(frozenset(c))
    return out


def weight(w):
    return sum(1 for c in w if c != "I")


def cx_words(k, target):
    # controlled-X on `target`, controls on all other qubits:
    # exp[-i(pi/2) Pi (I-X)], Pi = prod (I +/- Z)/2 expands into Z_S and X_t Z_S words
    key = (k, target)
    if key in CX_CACHE:
        return CX_CACHE[key]
    controls = [q for q in range(k) if q != target]
    words = set()
    for s in subsets(controls):
        for t in ("I", "X"):
            w = letters(k, s, target, t)
            if weight(w) > 0:
                words.add(w)
    res = tuple(sorted(words))
    CX_CACHE[key] = res
    return res


def cu2_words(k, target):
    # controlled U(2): controlled phase + controlled Euler Rz, Ry, Rz
    key = (k, target)
    if key in CU2_CACHE:
        return CU2_CACHE[key]
    controls = [q for q in range(k) if q != target]
    words = []
    for s in subsets(controls):
        w = letters(k, s, target, "I")
        if weight(w) > 0:
            words.append(w)
    for tl in ("Z", "Y", "Z"):
        for s in subsets(controls):
            words.append(letters(k, s, target, tl))
    res = tuple(words)
    CU2_CACHE[key] = res
    return res


def two_level_rotations(k, a, b):
    # Gray path: move b next to a by flipping differing bits one at a time,
    # apply the controlled U(2) on the last differing bit, then undo the swaps.
    diff = [q for q in range(k) if ((a ^ b) >> q) & 1]
    swap_targets = diff[:-1]
    final_target = diff[-1]
    words = []
    for t in swap_targets:
        words.extend(cx_words(k, t))
    words.extend(cu2_words(k, final_target))
    for t in reversed(swap_targets):
        words.extend(cx_words(k, t))
    return words


def quantity(k):
    d = 2 ** k
    total = 0
    maxw = 0
    for a, b in itertools.combinations(range(d), 2):
        words = two_level_rotations(k, a, b)
        total += len(words)
        for w in words:
            wt = weight(w)
            if wt > maxw:
                maxw = wt
    # diagonal remainder: exp of every nonidentity Z-word
    for s in subsets(list(range(k))):
        w = letters(k, s, -1, "I")
        if weight(w) > 0:
            total += 1
            if weight(w) > maxw:
                maxw = weight(w)
    if maxw > k:
        return 10 ** 12
    return total


def bound(k):
    d = 2 ** k
    return (d * (d - 1) // 2) * (2 * (k - 1) * (d - 1) + 2 ** (k + 1) - 1) + d - 1
