import math


def ident(n):
    return [[1.0 + 0j if i == j else 0j for j in range(n)] for i in range(n)]


def matmul(A, B):
    n = len(A)
    return [[sum(A[i][k] * B[k][j] for k in range(n)) for j in range(n)] for i in range(n)]


def matadd(A, B):
    n = len(A)
    return [[A[i][j] + B[i][j] for j in range(n)] for i in range(n)]


def expm_i(Hm, s):
    # exp(-i s Hm) by scaling, Taylor series and squaring
    n = len(Hm)
    nrm = max(sum(abs(x) for x in row) for row in Hm)
    k = 0
    while nrm * abs(s) / (2 ** k) > 0.5:
        k += 1
    A = [[-1j * s * Hm[i][j] / (2 ** k) for j in range(n)] for i in range(n)]
    term = ident(n)
    res = ident(n)
    for m in range(1, 26):
        term = matmul(term, A)
        term = [[x / m for x in row] for row in term]
        res = matadd(res, term)
    for step in range(k):
        res = matmul(res, res)
    return res


def matpow(A, r):
    result = ident(len(A))
    base = A
    e = r
    while e > 0:
        if e % 2 == 1:
            result = matmul(result, base)
        base = matmul(base, base)
        e = e // 2
    return result


def opnorm(D):
    n = len(D)
    Dh = [[D[j][i].conjugate() for j in range(n)] for i in range(n)]
    M = matmul(Dh, D)
    starts = []
    for i in range(n):
        starts.append([1.0 + 0j if j == i else 0j for j in range(n)])
    starts.append([1.0 + 0j for j in range(n)])
    starts.append([(1.0 if j % 2 == 0 else -1.0) + 0.3j * (j + 1) for j in range(n)])
    starts.append([math.cos(1.7 * j + 0.4) + 1j * math.sin(0.9 * j * j + 0.2) for j in range(n)])
    best = 0.0
    for v0 in starts:
        nv = math.sqrt(sum(abs(x) ** 2 for x in v0))
        v = [x / nv for x in v0]
        for it in range(300):
            w = [sum(M[i][j] * v[j] for j in range(n)) for i in range(n)]
            lam = sum(v[i].conjugate() * w[i] for i in range(n)).real
            if lam > best:
                best = lam
            nw = math.sqrt(sum(abs(x) ** 2 for x in w))
            if nw < 1e-300:
                break
            v = [x / nw for x in w]
    return math.sqrt(max(best, 0.0))


def graphcolors(g):
    if g == 0:
        return [[(0, 1)], [(1, 2)]]
    return [[(0, 1)], [(1, 2)], [(0, 2)]]


def fieldvec(f):
    options = [(1.0, 1.0, 1.0), (0.0, 0.0, 0.0), (2.0, -1.0, 0.5), (0.3, -0.7, 1.3)]
    return options[f]


def diagmat(hs):
    dim = 8
    out = [[0j for j in range(dim)] for i in range(dim)]
    for x in range(dim):
        out[x][x] = sum(hs[q] * (1 - 2 * ((x >> q) & 1)) for q in range(3)) + 0j
    return out


def xxmat(edge):
    dim = 8
    mask = (1 << edge[0]) | (1 << edge[1])
    out = [[0j for j in range(dim)] for i in range(dim)]
    for x in range(dim):
        out[x][x ^ mask] = 1.0 + 0j
    return out


def scale(A, c):
    return [[c * x for x in row] for row in A]


def quantity(g, f, a, t, e):
    alpha = a / 2.0
    T = float(t)
    eps = e / 20.0
    hs = fieldvec(f)
    colors = graphcolors(g)
    edges = [ed for col in colors for ed in col]
    deg = [0, 0, 0]
    for ed in edges:
        deg[ed[0]] += 1
        deg[ed[1]] += 1
    OG = sum(d * (d - 1) // 2 for d in deg)
    WG = sum(abs(hs[i]) * (deg[i] * (deg[i] - 1) // 2) for i in range(3))
    rold = max(1, math.ceil(alpha ** 2 * OG * T ** 2 / eps))
    rcubic = max(1, math.ceil(math.sqrt(2.0 * alpha ** 2 * WG * T ** 3 / (3.0 * eps))))
    r = min(rold, rcubic)
    delta = T / r
    H0 = diagmat(hs)
    H1 = []
    for col in colors:
        acc = [[0j for j in range(8)] for i in range(8)]
        for ed in col:
            acc = matadd(acc, xxmat(ed))
        H1.append(acc)
    Hfull = H0
    for m in H1:
        Hfull = matadd(Hfull, scale(m, alpha))
    U = expm_i(Hfull, T)
    Es = [expm_i(matadd(H0, scale(m, alpha)), delta) for m in H1]
    P = expm_i(H0, -delta)
    S = Es[0]
    for gi in range(1, len(Es)):
        S = matmul(matmul(S, P), Es[gi])
    Sr = matpow(S, r)
    D = [[U[i][j] - Sr[i][j] for j in range(8)] for i in range(8)]
    return opnorm(D)


def bound(g, f, a, t, e):
    return e / 20.0 + 1e-9
