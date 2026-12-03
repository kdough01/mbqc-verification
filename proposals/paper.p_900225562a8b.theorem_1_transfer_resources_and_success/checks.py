def build_stream(n, h, x, r, y, c, b):
    w = 4 * n + 7
    stream = []
    pos = 0
    for i in range(h):
        stream.append(('J', pos % w, 0))
        pos += 1
    for i in range(x + r):
        q = pos % w
        stream.append(('J', q, 0))
        stream.append(('J', q, 0))
        pos += 1
    for i in range(y):
        q = pos % w
        for k in range(8):
            stream.append(('J', q, 0))
        pos += 1
    for i in range(c):
        a = pos % w
        t = (pos + 1) % w
        stream.append(('J', t, 0))
        stream.append(('CZ', a, t))
        stream.append(('J', t, 0))
        pos += 1
    for i in range(b):
        qs = [pos % w, (pos + 1) % w, (pos + 2) % w]
        pairs = [(0, 1), (1, 2), (0, 2), (0, 1), (1, 2), (0, 2)]
        for p in pairs:
            for k in range(4):
                stream.append(('J', qs[k % 3], 0))
            stream.append(('CZ', qs[p[0]], qs[p[1]]))
        for k in range(4):
            stream.append(('J', qs[k % 3], 0))
        pos += 1
    return w, stream


def quantity(n, h, x, r, y, c, b):
    w, stream = build_stream(n, h, x, r, y, c, b)
    current = list(range(w))
    nv = w
    edges = set()
    for op in stream:
        if op[0] == 'J':
            q = op[1]
            new = nv
            nv += 1
            key = (min(current[q], new), max(current[q], new))
            if key in edges:
                edges.remove(key)
            else:
                edges.add(key)
            current[q] = new
        else:
            u = current[op[1]]
            v = current[op[2]]
            key = (min(u, v), max(u, v))
            if key in edges:
                edges.remove(key)
            else:
                edges.add(key)
    return len(edges)


def bound(n, h, x, r, y, c, b):
    K = h + 2 * x + 2 * r + 8 * y + 2 * c + 28 * b
    C = c + 6 * b
    return K + C
