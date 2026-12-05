import itertools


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


def pair_words(k, a, b):
    # a and b differ in exactly one bit t (Gray-adjacent). The factor is an SU(2)
    # element on span{a,b}, controlled on the other k-1 qubits matching the pattern:
    # controlled Rz (align relative phase) then controlled Ry (zero the entry).
    diff = a ^ b
    if diff == 0 or (diff & (diff - 1)) != 0:
        return None
    target = diff.bit_length() - 1
    controls = [q for q in range(k) if q != target]
    words = []
    for tl in ("Z", "Y"):
        for s in subsets(controls):
            words.append(letters(k, s, target, tl))
    return words


def quantity(k):
    d = 2 ** k
    total = 0
    maxw = 0
    gray = [i ^ (i >> 1) for i in range(d)]
    # column c: eliminate bottom-up with adjacent (Gray-neighbour) Givens rotations
    for c in range(d - 1):
        for m in range(d - 1, c, -1):
            words = pair_words(k, gray[m - 1], gray[m])
            if words is None:
                return 10 ** 12
            total += len(words)
            for w in words:
                wt = weight(w)
                if wt > maxw:
                    maxw = wt
    # diagonal remainder: one rotation per non-identity Z-word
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
    p = d * (d - 1) // 2
    return p * d + d - 1
