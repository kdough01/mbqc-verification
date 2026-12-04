import itertools


def quantity(k):
    d = 2 ** k
    controls = list(itertools.product('IZ', repeat=k - 1))
    block = []
    # 2(k-1) generalized controlled-X swaps, each exp[-i(pi/2) Pi (I - X)]:
    # Pi expands into Z-words on the controls; I part and X part on the target.
    for swap in range(2 * (k - 1)):
        for c in controls:
            word = ''.join(c)
            if 'Z' in word:
                block.append(('swap', swap, word + 'I'))
            block.append(('swap', swap, word + 'X'))
    # controlled U(2): controlled phase (Z-words on controls, non-identity)
    for c in controls:
        word = ''.join(c)
        if 'Z' in word:
            block.append(('phase', 0, word + 'I'))
    # three controlled Euler rotations (Z, Y, Z axes)
    for axis in 'ZYZ':
        for c in controls:
            block.append(('euler', axis, ''.join(c) + axis))
    pairs = sum(1 for p in itertools.combinations(range(d), 2))
    total = pairs * len(block)
    # diagonal remainder: non-identity Z-words on k qubits
    for w in itertools.product('IZ', repeat=k):
        if 'Z' in w:
            total += 1
    return total


def bound(k):
    d = 2 ** k
    return (d * (d - 1) // 2) * (2 * (k - 1) * (d - 1) + 2 ** (k + 1) - 1) + d - 1
