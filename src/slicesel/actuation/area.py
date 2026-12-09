"""Exact exterior ring of a set of edge-adjacent Milan grid polygons."""


def booking_area(cells, polygons):
    edges = set()
    for cell in cells:
        if cell not in polygons:
            return None, f"serviceArea: falta a geometria da célula {cell}."
        ring = tuple(map(tuple, polygons[cell]))
        for a, b in zip(ring, ring[1:]):
            if (b, a) in edges:
                edges.remove((b, a))
            else:
                edges.add((a, b))
    # Internal grid edges cancel. A simple polygon must have exactly one cycle.
    following = dict(edges)
    if not edges or len(following) != len(edges) or set(following) != set(following.values()):
        return None, "serviceArea: as células não formam um polígono simples."
    first = point = min(following)
    boundary = []
    while point in following:
        boundary.append({"longitude": point[0], "latitude": point[1]})
        point = following.pop(point)
    if point != first or following:
        return None, "serviceArea: a cobertura tem zonas separadas ou um anel interior."
    return {"areaType": "POLYGON", "boundary": boundary}, None


def area_problem(area):
    """Validate the circle or simple polygon carried by an offline booking."""
    from math import isfinite

    def valid_number(value):
        return type(value) in (float, int) and isfinite(value)

    def coordinates(point):
        if not isinstance(point, dict):
            return None
        x, y = point.get("longitude"), point.get("latitude")
        if valid_number(x) and valid_number(y) and -180 <= x <= 180 and -90 <= y <= 90:
            return x, y
        return None

    if not area:
        return "serviceArea: geometria indisponível."
    if area.get("areaType") == "CIRCLE":
        radius = area.get("radius")
        if not coordinates(area.get("center")) or not valid_number(radius) or radius < 1:
            return "serviceArea: o círculo exige um centro válido e um raio de pelo menos um metro."
        return None
    if area.get("areaType") != "POLYGON":
        return "serviceArea: formato de área desconhecido."
    points = [coordinates(p) for p in area.get("boundary", ())]
    if not 3 <= len(points) <= 15:
        return f"serviceArea: o contorno exato tem {len(points)} vértices (limite CAMARA: 3 a 15)."
    if None in points or len(set(points)) != len(points):
        return "serviceArea: coordenadas inválidas ou vértices repetidos."

    def orientation(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on_edge(a, b, p):
        return all(min(lo, hi) <= v <= max(lo, hi) for lo, hi, v in zip(a, b, p))

    edges = list(zip(points, points[1:] + points[:1]))
    if all(orientation(points[0], points[1], p) == 0 for p in points[2:]):
        return "serviceArea: polígono sem área."
    for i, (a, b) in enumerate(edges):
        for c, d in edges[i + 2:]:
            if d == a:
                continue
            x, y = orientation(a, b, c), orientation(a, b, d)
            u, v = orientation(c, d, a), orientation(c, d, b)
            if ((x*y < 0 and u*v < 0) or (x == 0 and on_edge(a,b,c)) or (y == 0 and on_edge(a,b,d))
                    or (u == 0 and on_edge(c,d,a)) or (v == 0 and on_edge(c,d,b))):
                return "serviceArea: cruzamento no contorno do polígono."
    return None
