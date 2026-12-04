import itertools


def quantity(k):
    d = 2 ** k
    controls = list(itertools.product('IZ', repeat=k - 1))
    block = []
    # Gray-path conjugation: 2(k-1) generalized controlled-X swaps, each exactly X on
    # the target when the controls match; exp[-i(pi/2) Pi (I - X)] with Pi expanded
    # into Z-words on the controls (I-part non-identity only, plus the X-part).
    for swap in range(2 * (k - 1)):
        for c in controls:
            word = ''.join(c)
            if 'Z' in word:
                block.append(('swap', swap, word + 'I'))
            block.append(('swap', swap, word + 'X'))
    # Two-level factor zeroing one entry: controlled SU(2) = controlled Rz then
    # controlled Ry. Any leftover phase goes into the diagonal remainder.
    for axis in 'ZY':
        for c in controls:
            block.append(('euler', axis, ''.join(c) + axis))
    pairs = len(list(itertools.combinations(range(d), 2)))
    total = pairs * len(block)
    # diagonal remainder: non-identity Z-words on k qubits
    for w in itertools.product('IZ', repeat=k):
        if 'Z' in w:
            total += 1
    return total


def bound(k):
    d = 2 ** k
    return (d * (d - 1) // 2) * (2 * (k - 1) * (d - 1) + d) + d - 1
