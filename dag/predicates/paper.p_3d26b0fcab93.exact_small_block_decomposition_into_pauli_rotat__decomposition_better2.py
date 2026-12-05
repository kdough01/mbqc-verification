import itertools


def quantity(k):
    d = 2 ** k
    controls = list(itertools.product('IZ', repeat=k - 1))
    # Words of one generalized controlled-X swap: exp[-i(pi/2) Pi (I - X)] with Pi
    # expanded into Z-words on the k-1 controls (I-part only when a Z is present).
    swapwords = []
    for c in controls:
        word = ''.join(c)
        if 'Z' in word:
            swapwords.append(word + 'I')
        swapwords.append(word + 'X')
    # Controlled Rz then controlled Ry (leftover phases go to the diagonal remainder).
    eulerwords = []
    for axis in 'ZY':
        for c in controls:
            eulerwords.append(''.join(c) + axis)
    total = 0
    for a, b in itertools.combinations(range(d), 2):
        h = bin(a ^ b).count('1')
        # Gray path: h-1 swaps to bring a next to b, then back after the factor.
        total += 2 * (h - 1) * len(swapwords) + len(eulerwords)
    # diagonal remainder: non-identity Z-words on k qubits
    for w in itertools.product('IZ', repeat=k):
        if 'Z' in w:
            total += 1
    return total


def bound(k):
    d = 2 ** k
    p = d * (d - 1) // 2
    return d * p + 2 * (d - 1) * (k * 4 ** (k - 1) - p) + d - 1
