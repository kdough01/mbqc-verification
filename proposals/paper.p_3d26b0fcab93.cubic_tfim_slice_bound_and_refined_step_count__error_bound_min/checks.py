import math

GRAPHS = [
    [[(0, 1)], [(1, 2)]],
    [[(0, 1)], [(1, 2)], [(0, 2)]],
]

FIELDS = [
    (0, 0, 0),
    (2, 2, 2),
    (1, -2, 3),
    (0, 2, -1),
    (-3, 1, 2),
    (4, 4, 4),
]

DIM = 8


def params(g, f, a, t, r):
    h = [k / 2.0 for k in FIELDS[f]]
    alpha = a / 2.0
    T = t / 2.0
    return GRAPHS[g], h, alpha, T


def identity():
    return [[1.0 + 0j if i == j else 0j for j in range(DIM)] for i in range(DIM)]


def matmul(A, B):
    cols = list(zip(*B))
    return [[sum(x * y for x, y in zip(row, col)) for col in cols] for row in A]


def add(A, B):
    return [[x + y for x, y in zip(ra, rb)] for ra, rb in zip(A, B)]


def sub(A, B):
    return [[x - y for x, y in zip(ra, rb)] for ra, rb in zip(A, B)]


def scale(A, c):
    return [[x * c for x in row] for row in A]


def h0_matrix(h):
    M = [[0j for j in range(DIM)] for i in range(DIM)]
    for x in range(DIM):
        val = 0.0
        for i in range(3):
            val += h[i] * (1.0 - 2.0 * ((x >> i) & 1))
        M[x][x] = val + 0j
    return M


def h1_matrix(edges):
    M = [[0j for j in range(DIM)] for i in range(DIM)]
    for (i, j) in edges:
        mask = (1 << i) | (1 << j)
        for x in range(DIM):
            M[x ^ mask][x] += 1.0
    return M


def expm(H, s):
    # exp(-i s H) for Hermitian H: scaling and squaring with Taylor series
    nb = abs(s) * max(sum(abs(v) for v in row) for row in H)
    k = 0
    if nb > 0.5:
        k = int(math.ceil(math.log2(nb / 0.5)))
    A = scale(H, -1j * s / (2.0 ** k))
    result = identity()
    term = identity()
    for m in range(1, 30):
        term = scale(matmul(term, A), 1.0 / m)
        result = add(result, term)
    for sq in range(k):
        result = matmul(result, result)
    return result


def matpow(U, r):
    R = identity()
    for step in range(r):
        R = matmul(R, U)
    return R


def dagger(A):
    return [[A[j][i].conjugate() for j in range(DIM)] for i in range(DIM)]


def opnorm(D):
    A = matmul(dagger(D), D)
    best = 0.0
    starts = [
        [1.0 + 0j for i in range(DIM)],
        [1.0 + 0.3j * (i + 1) for i in range(DIM)],
        [(-1.0) ** i + 0.1j * i for i in range(DIM)],
        [math.cos(1.7 * i + 0.4) + 1j * math.sin(0.9 * i + 0.2) for i in range(DIM)],
    ]
    for v in starts:
        for it in range(300):
            w = [sum(A[i][j] * v[j] for j in range(DIM)) for i in range(DIM)]
            nw = math.sqrt(sum(abs(c) ** 2 for c in w))
            if nw == 0.0:
                break
            v = [c / nw for c in w]
        w = [sum(A[i][j] * v[j] for j in range(DIM)) for i in range(DIM)]
        nv2 = sum(abs(c) ** 2 for c in v)
        if nv2 > 0:
            ray = sum((v[i].conjugate() * w[i]).real for i in range(DIM)) / nv2
            if ray > best:
                best = ray
    return math.sqrt(max(best, 0.0))


def quantity(g, f, a, t, r):
    classes, h, alpha, T = params(g, f, a, t, r)
    H0 = h0_matrix(h)
    H1 = [h1_matrix(c) for c in classes]
    Htot = H0
    for M in H1:
        Htot = add(Htot, scale(M, alpha))
    exact = expm(Htot, T)
    d = T / r
    free_back = expm(H0, -d)  # exp(+i d H0)
    S = None
    for M in H1:
        E = expm(add(H0, scale(M, alpha)), d)
        if S is None:
            S = E
        else:
            S = matmul(matmul(S, free_back), E)
    approx = matpow(S, r)
    return opnorm(sub(exact, approx))


def bound(g, f, a, t, r):
    classes, h, alpha, T = params(g, f, a, t, r)
    deg = [0, 0, 0]
    for c in classes:
        for (i, j) in c:
            deg[i] += 1
            deg[j] += 1
    O = sum(math.comb(x, 2) for x in deg)
    W = sum(abs(h[i]) * math.comb(deg[i], 2) for i in range(3))
    b1 = alpha ** 2 * O * T ** 2 / r
    b2 = 2.0 * alpha ** 2 * W * T ** 3 / (3.0 * r ** 2)
    # 1e-9: floating-point allowance for matrix-exponential roundoff
    # (needed where the exact error and bound are both 0).
    return min(b1, b2) + 1e-9
