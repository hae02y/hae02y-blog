"""처음 만나는 로보틱스 16장 — 파지 해석 실험.

실험 목록 (numpy, scipy, matplotlib만 사용, 시드 고정)

1. 2D 볼록 다각형 위의 접촉으로 파지 렌치 공간(GWS)을 만들고
   - 볼록 껍질 검사(원점이 껍질 내부에 있는가)와
   - 선형계획(LP) 검사(모든 계수가 양수인 G alpha = 0 해가 있는가)
   가 같은 답을 내는지 무작위 파지 2000개로 비교한다.
   2접촉 파지는 Nguyen의 기하 조건(두 접촉을 잇는 선분이 양쪽 마찰 원뿔 안)과도 비교한다.
2. Ferrari-Canny epsilon(L1, L-inf)과 부피 지표를 마찰 계수 mu에 대해 그린다.
   (정렬된 2손가락, 15도 어긋난 2손가락, 3손가락, 마찰 없는 4접촉 형태 닫힘)
3. 접촉 위치 잡음에 대한 민감도: 2손가락 후보 파지 300개의 명목 epsilon과
   잡음 아래 기대 epsilon(강건 지표)을 비교하고, 잡음 크기별 force closure 확률을 그린다.
4. 3D 마찰 원뿔의 다각형 근사: 원뿔 모서리 수 m에 따른 epsilon 수렴,
   두 점 접촉(PCwF)과 부드러운 손가락(soft finger) 대비.

실행: python experiment.py
"""
from __future__ import annotations

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.optimize import linprog
from scipy.spatial import ConvexHull, QhullError
from scipy.stats import spearmanr

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

SEED = 0
OUT = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."
TOL = 1e-9

# ---------------------------------------------------------------------------
# 물체: 볼록 육각형 (단위 m). 꼭짓점은 반시계 방향.
# ---------------------------------------------------------------------------
POLY = np.array([
    [0.00, 0.00],
    [0.08, -0.01],
    [0.12, 0.03],
    [0.11, 0.07],
    [0.04, 0.09],
    [-0.02, 0.05],
])


def polygon_centroid(P: np.ndarray) -> np.ndarray:
    x, y = P[:, 0], P[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cross = x * yn - xn * y
    A = cross.sum() / 2
    cx = ((x + xn) * cross).sum() / (6 * A)
    cy = ((y + yn) * cross).sum() / (6 * A)
    return np.array([cx, cy])


COM = polygon_centroid(POLY)
RHO = np.max(np.linalg.norm(POLY - COM, axis=1))  # 토크 정규화 길이
EDGE_LEN = np.linalg.norm(np.roll(POLY, -1, axis=0) - POLY, axis=1)
PERIM = EDGE_LEN.sum()
CUM = np.concatenate([[0.0], np.cumsum(EDGE_LEN)])


def contact_at(arc: float) -> tuple[np.ndarray, np.ndarray]:
    """둘레 길이 좌표 arc(0~PERIM, 순환)에서 접촉점과 안쪽 법선."""
    arc = arc % PERIM
    i = int(np.searchsorted(CUM, arc, side="right") - 1)
    i = min(i, len(POLY) - 1)
    a, b = POLY[i], POLY[(i + 1) % len(POLY)]
    s = (arc - CUM[i]) / EDGE_LEN[i]
    p = a + s * (b - a)
    t = (b - a) / EDGE_LEN[i]
    n = np.array([-t[1], t[0]])  # 반시계 다각형에서 왼쪽 = 안쪽
    return p, n


def cross2(a: np.ndarray, b: np.ndarray) -> float:
    return a[0] * b[1] - a[1] * b[0]


def primitive_wrenches_2d(points, normals, mu: float) -> list[np.ndarray]:
    """접촉마다 마찰 원뿔 모서리(법선 성분 1)를 렌치 (fx, fy, tau/rho)로 바꾼다.

    반환: 접촉별 (k, 3) 배열의 리스트. mu=0이면 k=1(법선만).
    """
    out = []
    for p, n in zip(points, normals):
        t = np.array([-n[1], n[0]])
        forces = [n] if mu == 0 else [n + mu * t, n - mu * t]
        r = p - COM
        out.append(np.array([[f[0], f[1], cross2(r, f) / RHO] for f in forces]))
    return out


# ---------------------------------------------------------------------------
# 품질 지표와 force closure 검사
# ---------------------------------------------------------------------------

def hull_metrics(W: np.ndarray) -> tuple[bool, float, float]:
    """점 집합 W의 볼록 껍질로 (force closure 여부, epsilon, 부피)."""
    d = W.shape[1]
    if np.linalg.matrix_rank(W, tol=1e-10) < d:
        return False, 0.0, 0.0
    try:
        hull = ConvexHull(W)
    except QhullError:
        return False, 0.0, 0.0
    # equations: n.x + off <= 0 가 내부. n은 단위벡터 -> 원점까지 거리 = -off
    dist = -hull.equations[:, -1]
    eps = float(dist.min())
    fc = eps > TOL
    return fc, max(eps, 0.0), float(hull.volume)


def gws_l1(per_contact: list[np.ndarray]) -> np.ndarray:
    """L1 GWS: 법선 힘 합 <= 1. 모든 원시 렌치의 합집합 껍질."""
    return np.vstack(per_contact)


def gws_linf(per_contact: list[np.ndarray]) -> np.ndarray:
    """L-inf GWS: 접촉마다 법선 힘 <= 1. 접촉별 conv{0, w_ij}의 민코프스키 합."""
    pts = np.zeros((1, per_contact[0].shape[1]))
    for C in per_contact:
        opts = np.vstack([np.zeros((1, C.shape[1])), C])
        pts = (pts[:, None, :] + opts[None, :, :]).reshape(-1, C.shape[1])
    return pts


def lp_force_closure(W: np.ndarray) -> tuple[bool, float]:
    """G alpha = 0, sum alpha = 1, alpha_j >= t 에서 t를 최대화. t>0 이고 rank G = d 면 FC."""
    m, d = W.shape
    if np.linalg.matrix_rank(W, tol=1e-10) < d:
        return False, 0.0
    # 변수 x = (alpha_1..alpha_m, t), 목적: -t 최소화
    c = np.zeros(m + 1)
    c[-1] = -1.0
    A_eq = np.zeros((d + 1, m + 1))
    A_eq[:d, :m] = W.T
    A_eq[d, :m] = 1.0
    b_eq = np.zeros(d + 1)
    b_eq[d] = 1.0
    A_ub = np.hstack([-np.eye(m), np.ones((m, 1))])  # t - alpha_j <= 0
    b_ub = np.zeros(m)
    bounds = [(0, None)] * m + [(None, None)]
    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if res.status != 0:
        return False, 0.0
    t = float(res.x[-1])
    return t > 1e-9, t


def nguyen_two_finger(p1, n1, p2, n2, mu: float) -> bool:
    """두 접촉을 잇는 선분이 양쪽 마찰 원뿔 내부(엄밀)에 있으면 FC (Nguyen 1988)."""
    if mu <= 0:
        return False
    half = np.arctan(mu)
    d = p2 - p1
    d = d / np.linalg.norm(d)
    a1 = np.arccos(np.clip(np.dot(d, n1), -1, 1))
    a2 = np.arccos(np.clip(np.dot(-d, n2), -1, 1))
    return a1 < half - 1e-12 and a2 < half - 1e-12


def grasp_quality(arcs, mu: float) -> dict:
    pts, nrm = zip(*[contact_at(a) for a in arcs])
    pc = primitive_wrenches_2d(pts, nrm, mu)
    fc1, e1, v1 = hull_metrics(gws_l1(pc))
    fci, ei, vi = hull_metrics(gws_linf(pc))
    return {"fc": fc1, "eps_l1": e1, "vol_l1": v1, "eps_linf": ei, "vol_linf": vi}


def arc_of_point(p: np.ndarray) -> float:
    """다각형 경계 위 점의 둘레 좌표 (가장 가까운 변에 투영)."""
    best = (np.inf, 0.0)
    for i in range(len(POLY)):
        a, b = POLY[i], POLY[(i + 1) % len(POLY)]
        s = np.clip(np.dot(p - a, b - a) / EDGE_LEN[i] ** 2, 0, 1)
        q = a + s * (b - a)
        dist = np.linalg.norm(p - q)
        if dist < best[0]:
            best = (dist, CUM[i] + s * EDGE_LEN[i])
    return best[1]


def ray_hit(origin: np.ndarray, direction: np.ndarray) -> float:
    """origin에서 direction으로 쏜 반직선이 다각형 경계와 만나는 가장 먼 점의 둘레 좌표."""
    best_t, best_arc = -np.inf, None
    for i in range(len(POLY)):
        a, b = POLY[i], POLY[(i + 1) % len(POLY)]
        M = np.column_stack([direction, a - b])
        if abs(np.linalg.det(M)) < 1e-14:
            continue
        t, s = np.linalg.solve(M, a - origin)
        if t > 1e-9 and -1e-12 <= s <= 1 + 1e-12 and t > best_t:
            best_t, best_arc = t, CUM[i] + s * EDGE_LEN[i]
    return best_arc


# ---------------------------------------------------------------------------
# 실험 1: 두 검사의 일치
# ---------------------------------------------------------------------------

def exp1_agreement(rng: np.random.Generator) -> dict:
    n_total, agree, n_fc = 2000, 0, 0
    two_total, two_agree = 0, 0
    for _ in range(n_total):
        k = rng.integers(2, 5)
        arcs = rng.uniform(0, PERIM, size=k)
        mu = float(rng.choice([0.0, rng.uniform(0.05, 1.0)], p=[0.15, 0.85]))
        pts, nrm = zip(*[contact_at(a) for a in arcs])
        W = gws_l1(primitive_wrenches_2d(pts, nrm, mu))
        fc_h, _, _ = hull_metrics(W)
        fc_lp, _ = lp_force_closure(W)
        agree += int(fc_h == fc_lp)
        n_fc += int(fc_h)
        if k == 2:
            two_total += 1
            two_agree += int(fc_h == nguyen_two_finger(pts[0], nrm[0], pts[1], nrm[1], mu))
    return {"n": n_total, "agree": agree, "n_fc": n_fc, "two_n": two_total, "two_agree": two_agree}


# ---------------------------------------------------------------------------
# 실험 2: 품질 지표 vs 마찰 계수
# ---------------------------------------------------------------------------

def exp_form_closure(rng: np.random.Generator, n: int = 4000) -> dict:
    """마찰 없는 접촉 k개(3, 4, 5)를 무작위로 놓았을 때 형태 닫힘(1차) 비율과 최고 epsilon 파지."""
    out = {}
    for k in (3, 4, 5):
        count, best_eps, best_arcs = 0, 0.0, None
        for _ in range(n):
            arcs = rng.uniform(0, PERIM, size=k)
            q = grasp_quality(arcs, 0.0)
            count += int(q["fc"])
            if q["eps_l1"] > best_eps:
                best_eps, best_arcs = q["eps_l1"], list(arcs)
        out[k] = {"count": count, "n": n, "best_eps": best_eps, "best_arcs": best_arcs}
    return out


def named_grasps(four: list[float]) -> dict[str, list[float]]:
    # 정렬된 2손가락: 변 1(오른쪽 아래)과 그 맞은편, 질량중심을 지나는 법선 방향
    p_mid, n_mid = contact_at(CUM[1] + 0.5 * EDGE_LEN[1])
    a1 = CUM[1] + 0.5 * EDGE_LEN[1]
    a2 = ray_hit(p_mid, n_mid)
    aligned = [a1, a2]
    # 15도 어긋난 2손가락: 같은 첫 접촉에서 법선을 15도 돌린 방향의 맞은편
    ang = np.deg2rad(15)
    R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    a3 = ray_hit(p_mid, R @ n_mid)
    tilted = [a1, a3]
    three = [CUM[0] + 0.5 * EDGE_LEN[0], CUM[2] + 0.5 * EDGE_LEN[2], CUM[4] + 0.5 * EDGE_LEN[4]]
    return {"aligned": aligned, "tilted15": tilted, "three": three, "four_frictionless": four}


def tilt_angles(arcs) -> tuple[float, float]:
    (p1, n1), (p2, n2) = contact_at(arcs[0]), contact_at(arcs[1])
    d = (p2 - p1) / np.linalg.norm(p2 - p1)
    return (np.degrees(np.arccos(np.dot(d, n1))), np.degrees(np.arccos(np.dot(-d, n2))))


def exp2_mu_sweep(four: list[float]) -> dict:
    g = named_grasps(four)
    mus = np.linspace(0, 1.0, 101)
    res = {k: {"eps_l1": [], "eps_linf": [], "vol_l1": []} for k in g}
    for mu in mus:
        for k, arcs in g.items():
            q = grasp_quality(arcs, float(mu))
            for key in res[k]:
                res[k][key].append(q[key])
    for k in res:
        for key in res[k]:
            res[k][key] = np.array(res[k][key])
    return {"mus": mus, "res": res, "grasps": g}


# ---------------------------------------------------------------------------
# 실험 3: 접촉 위치 잡음 민감도 (2손가락 후보)
# ---------------------------------------------------------------------------

def robust_eps(arcs, mu: float, sigma: float, rng, n: int = 200, mu_sd: float = 0.0):
    vals, fcs = np.empty(n), np.empty(n, dtype=bool)
    for i in range(n):
        a = np.asarray(arcs) + sigma * rng.standard_normal(len(arcs))
        m = mu if mu_sd == 0 else float(np.clip(mu + mu_sd * rng.standard_normal(), 0, 1))
        q = grasp_quality(a, m)
        vals[i], fcs[i] = q["eps_l1"], q["fc"]
    return float(vals.mean()), float(fcs.mean())


def exp3_sensitivity(rng: np.random.Generator) -> dict:
    mu, sigma_main = 0.5, 0.004
    cands = []
    while len(cands) < 300:
        a1 = rng.uniform(0, PERIM)
        p1, n1 = contact_at(a1)
        # 평행 그리퍼 후보: 법선 근처 방향(±25도)으로 맞은편 접촉을 찾는다
        ang = np.deg2rad(rng.uniform(-25, 25))
        R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
        a2 = ray_hit(p1, R @ n1)
        if a2 is None:
            continue
        q = grasp_quality([a1, a2], mu)
        if q["fc"]:
            cands.append(([a1, a2], q["eps_l1"]))
    nominal = np.array([c[1] for c in cands])
    robust = np.empty(len(cands))
    pfc = np.empty(len(cands))
    for i, (arcs, _) in enumerate(cands):
        robust[i], pfc[i] = robust_eps(arcs, mu, sigma_main, rng, n=100, mu_sd=0.1)
    i_nom, i_rob = int(nominal.argmax()), int(robust.argmax())
    rank_nom_in_robust = int((robust > robust[i_nom]).sum()) + 1
    rho_s = float(spearmanr(nominal, robust).statistic)
    vdist = np.array([min_vertex_dist(arcs) for arcs, _ in cands])
    drop = nominal - robust
    top_nom = np.argsort(-nominal)[:20]
    top10_overlap = len(set(np.argsort(-nominal)[:10]) & set(np.argsort(-robust)[:10]))
    # 명목 상위 20개 중 잡음에 가장 크게 무너지는 파지
    i_brittle = int(top_nom[np.argmax(drop[top_nom])])
    rank_robust = {int(i): int((robust > robust[i]).sum()) + 1 for i in (i_nom, i_rob, i_brittle)}
    rank_nominal = {int(i): int((nominal > nominal[i]).sum()) + 1 for i in (i_nom, i_rob, i_brittle)}
    near = vdist < 0.003
    sigmas = np.array([0, 0.001, 0.002, 0.004, 0.006, 0.008, 0.012, 0.016])
    curves = {}
    for name, idx in [("nominal_best", i_nom), ("brittle", i_brittle)]:
        e_list, p_list = [], []
        for s in sigmas:
            e, p = robust_eps(cands[idx][0], mu, float(s), rng, n=400)
            e_list.append(e)
            p_list.append(p)
        curves[name] = {"eps": np.array(e_list), "pfc": np.array(p_list), "arcs": cands[idx][0], "idx": idx}
    return {"nominal": nominal, "robust": robust, "pfc": pfc, "i_nom": i_nom, "i_rob": i_rob,
            "i_brittle": i_brittle, "rank_robust": rank_robust, "rank_nominal": rank_nominal,
            "rank_nom_in_robust": rank_nom_in_robust, "spearman": rho_s, "vdist": vdist, "drop": drop,
            "top10_overlap": top10_overlap, "near_mask": near,
            "sigmas": sigmas, "curves": curves, "mu": mu, "sigma_main": sigma_main}


def min_vertex_dist(arcs) -> float:
    """접촉들 중 다각형 꼭짓점에 가장 가까운 거리 (둘레 방향, m)."""
    return float(min(min(abs(((a - x) + PERIM / 2) % PERIM - PERIM / 2) for x in CUM[:-1]) for a in arcs))


# ---------------------------------------------------------------------------
# 실험 4: 3D 마찰 원뿔의 다각형 근사와 soft finger
# ---------------------------------------------------------------------------

def tangent_basis(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    t1 = np.cross(n, a)
    t1 /= np.linalg.norm(t1)
    return t1, np.cross(n, t1)


def wrenches_3d(points, normals, mu: float, m: int, gamma: float | None, rho: float):
    """PCwF: 원뿔 모서리 m개. soft finger: 각 모서리에 비틀림 ±gamma (법선 힘 1당) 결합."""
    out = []
    for p, n in zip(points, normals):
        t1, t2 = tangent_basis(n)
        rows = []
        for j in range(m):
            th = 2 * np.pi * j / m
            f = n + mu * (np.cos(th) * t1 + np.sin(th) * t2)
            tau = np.cross(p, f)
            if gamma is None:
                rows.append(np.concatenate([f, tau / rho]))
            else:
                for sgn in (1.0, -1.0):
                    rows.append(np.concatenate([f, (tau + sgn * gamma * n) / rho]))
        out.append(np.array(rows))
    return out


def exp4_linearization() -> dict:
    h = 0.05  # 한 변 0.1 m 정육면체, 중심이 원점
    rho = np.sqrt(3) * h
    mu = 0.5
    # 3손가락 PCwF: +x 면, -x 면 두 점(위아래로 어긋남) -> 비틀림을 마찰로 견딤
    pts3 = [np.array([h, 0.0, 0.0]), np.array([-h, 0.0, 0.03]), np.array([-h, 0.0, -0.03])]
    nrm3 = [np.array([-1.0, 0, 0]), np.array([1.0, 0, 0]), np.array([1.0, 0, 0])]
    # 2손가락: 마주 보는 두 면 중앙
    pts2 = [np.array([h, 0.0, 0.0]), np.array([-h, 0.0, 0.0])]
    nrm2 = [np.array([-1.0, 0, 0]), np.array([1.0, 0, 0])]
    ms = [3, 4, 5, 6, 8, 12, 16, 24, 32]
    res = {"three_pcwf": [], "two_pcwf": [], "two_soft": [], "lower_bound": []}
    for m in ms:
        # 하한: 내접 m각형은 반지름 mu*cos(pi/m)인 원뿔을 품는다 -> 그 원뿔(m=48로 근사)의 epsilon
        _, e, _ = hull_metrics(gws_l1(wrenches_3d(pts3, nrm3, mu * np.cos(np.pi / m), 48, None, rho)))
        res["lower_bound"].append(e)
        _, e, _ = hull_metrics(gws_l1(wrenches_3d(pts3, nrm3, mu, m, None, rho)))
        res["three_pcwf"].append(e)
        _, e, _ = hull_metrics(gws_l1(wrenches_3d(pts2, nrm2, mu, m, None, rho)))
        res["two_pcwf"].append(e)
        _, e, _ = hull_metrics(gws_l1(wrenches_3d(pts2, nrm2, mu, m, 0.005, rho)))
        res["two_soft"].append(e)
    _, e_true, _ = hull_metrics(gws_l1(wrenches_3d(pts3, nrm3, mu, 64, None, rho)))
    gammas = [0.0, 0.001, 0.002, 0.005, 0.01, 0.02]
    soft = []
    for g in gammas:
        W = gws_l1(wrenches_3d(pts2, nrm2, mu, 16, g if g > 0 else None, rho))
        soft.append(hull_metrics(W)[1])
    ratio = [np.cos(np.pi / m) for m in ms]
    return {"ms": ms, "res": {k: np.array(v) for k, v in res.items()}, "inscribed": np.array(ratio),
            "e_true": e_true, "gammas": gammas, "soft": soft}


# ---------------------------------------------------------------------------
# 그림
# ---------------------------------------------------------------------------

def plot_setup_and_mu(e2: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), gridspec_kw={"width_ratios": [1, 1.35]})
    ax = axes[0]
    P = np.vstack([POLY, POLY[:1]])
    ax.fill(P[:, 0], P[:, 1], color="#eeeeee", edgecolor="#333333")
    ax.plot(*COM, "k+", ms=10)
    colors = {"aligned": "#1f77b4", "tilted15": "#d62728", "three": "#2ca02c", "four_frictionless": "#9467bd"}
    labels = {"aligned": "정렬 2손가락", "tilted15": "15° 어긋난 2손가락", "three": "3손가락",
              "four_frictionless": "마찰 없는 4접촉"}
    mu_show = 0.3
    for k, arcs in e2["grasps"].items():
        for a in arcs:
            p, n = contact_at(a)
            ax.plot(*p, "o", color=colors[k], ms=6)
            L = 0.025
            if k == "four_frictionless":
                ax.annotate("", p + L * n, p, arrowprops=dict(arrowstyle="->", color=colors[k]))
            else:
                t = np.array([-n[1], n[0]])
                for s in (1, -1):
                    d = (n + s * mu_show * t)
                    d = d / np.linalg.norm(d)
                    ax.plot([p[0], p[0] + L * d[0]], [p[1], p[1] + L * d[1]], color=colors[k], lw=1)
        if k in ("aligned", "tilted15"):
            p1, _ = contact_at(arcs[0])
            p2, _ = contact_at(arcs[1])
            ax.plot([p1[0], p2[0]], [p1[1], p2[1]], "--", color=colors[k], lw=0.8)
    ax.set_aspect("equal")
    ax.set_title("물체와 파지 (원뿔은 μ=0.3)")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    handles = [plt.Line2D([], [], color=colors[k], marker="o", ls="", label=labels[k]) for k in colors]
    ax.legend(handles=handles, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)

    ax = axes[1]
    for k in ("aligned", "tilted15", "three", "four_frictionless"):
        ax.plot(e2["mus"], e2["res"][k]["eps_l1"], color=colors[k], label=labels[k] + " (L1)")
        ax.plot(e2["mus"], e2["res"][k]["eps_linf"], color=colors[k], ls=":", lw=1.2)
    ax.set_xlabel("마찰 계수 μ")
    ax.set_ylabel("Ferrari-Canny ε")
    ax.set_title("μ에 따른 ε (실선 L1, 점선 L∞)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(f"{OUT}/epsilon-vs-friction.png", dpi=150)
    plt.close(fig)


def plot_sensitivity(e3: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    ax = axes[0]
    near = e3["near_mask"]
    ax.scatter(e3["nominal"][~near], e3["robust"][~near], s=10, alpha=0.6, color="#777777",
               label="꼭짓점에서 3 mm 이상")
    ax.scatter(e3["nominal"][near], e3["robust"][near], s=14, alpha=0.9, color="#ff7f0e",
               label="꼭짓점 3 mm 이내 접촉 포함")
    ax.scatter(e3["nominal"][e3["i_nom"]], e3["robust"][e3["i_nom"]], s=70, facecolor="none",
               edgecolor="#1f77b4", lw=2, label="명목 ε 1위", zorder=3)
    ax.scatter(e3["nominal"][e3["i_brittle"]], e3["robust"][e3["i_brittle"]], s=70, facecolor="none",
               edgecolor="#d62728", lw=2, label="명목 상위 20 중 하락 최대", zorder=3)
    lim = max(e3["nominal"].max(), e3["robust"].max()) * 1.05
    ax.plot([0, lim], [0, lim], "k--", lw=0.8)
    ax.set_xlabel("명목 ε (잡음 없음)")
    ax.set_ylabel("기대 ε (σ=4 mm, μ~N(0.5, 0.1))")
    ax.set_title(f"2손가락 후보 300개, 스피어만 ρ={e3['spearman']:.2f}")
    ax.legend(fontsize=7.5, loc="upper left")
    ax.grid(alpha=0.3)
    ax = axes[1]
    s_mm = e3["sigmas"] * 1000
    for name, c, lab in [("nominal_best", "#1f77b4", "명목 ε 1위"), ("brittle", "#d62728", "명목 상위 20 중 하락 최대")]:
        ax.plot(s_mm, e3["curves"][name]["pfc"], "o-", color=c, label=lab)
    ax.set_xlabel("접촉 위치 잡음 σ (mm, 둘레 방향)")
    ax.set_ylabel("force closure 확률")
    ax.set_ylim(0, 1.05)
    ax.set_title("잡음 크기별 force closure 유지 확률 (μ=0.5 고정)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(f"{OUT}/epsilon-sensitivity.png", dpi=150)
    plt.close(fig)


def plot_linearization(e4: dict) -> None:
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    r = e4["res"]
    ax.plot(e4["ms"], r["three_pcwf"] / e4["e_true"], "o-", label="m각형 근사의 ε")
    ax.plot(e4["ms"], r["lower_bound"] / e4["e_true"], "k--", lw=1, label="하한: 마찰 μcos(π/m) 원뿔의 ε")
    ax.axhline(1.0, color="#888888", lw=0.8)
    ax.set_xscale("log", base=2)
    ax.set_xticks(e4["ms"])
    ax.set_xticklabels([str(m) for m in e4["ms"]])
    ax.set_xlabel("원뿔 모서리 수 m")
    ax.set_ylabel("ε / ε(원뿔, m=64 근사)")
    ax.set_title("3손가락 점 접촉 파지에서 원뿔 근사의 수렴 (μ=0.5)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(f"{OUT}/cone-linearization.png", dpi=150)
    plt.close(fig)


def main() -> None:
    rng = np.random.default_rng(SEED)
    print(f"polygon centroid = {COM.round(4)}, rho = {RHO:.4f} m, perimeter = {PERIM:.4f} m")

    e1 = exp1_agreement(rng)  # 실험 1과 형태 닫힘 탐색은 같은 rng를 순서대로 쓴다
    print(f"[1] hull vs LP agreement: {e1['agree']}/{e1['n']}  (force closure {e1['n_fc']})")
    print(f"[1] two-finger hull vs Nguyen: {e1['two_agree']}/{e1['two_n']}")

    fcl = exp_form_closure(rng)
    for k, v in fcl.items():
        print(f"[0] frictionless k={k}: form closure {v['count']}/{v['n']}  best eps = {v['best_eps']:.4f}")
    e2 = exp2_mu_sweep(fcl[4]["best_arcs"])
    for k, arcs in e2["grasps"].items():
        res = e2["res"][k]
        fc_idx = np.nonzero(res["eps_l1"] > TOL)[0]
        mu_min = e2["mus"][fc_idx[0]] if len(fc_idx) else None
        i05 = int(np.argmin(np.abs(e2["mus"] - 0.5)))
        msg = (f"[2] {k:18s} first FC mu = {mu_min}  eps_l1(0.5) = {res['eps_l1'][i05]:.4f}  "
               f"eps_linf(0.5) = {res['eps_linf'][i05]:.4f}  vol_l1(0.5) = {res['vol_l1'][i05]:.5f}")
        if k in ("aligned", "tilted15"):
            a1, a2 = tilt_angles(arcs)
            msg += f"  cone angles = ({a1:.2f}, {a2:.2f}) deg"
        print(msg)
    print(f"[2] eps_l1 at mu=0 for four_frictionless = {e2['res']['four_frictionless']['eps_l1'][0]:.4f}")
    i10 = len(e2["mus"]) - 1
    print("[2] eps_l1 at mu=1.0: " + ", ".join(f"{k}={e2['res'][k]['eps_l1'][i10]:.4f}" for k in e2["res"]))

    e3 = exp3_sensitivity(np.random.default_rng(SEED + 3))
    print(f"[3] spearman(nominal, robust) = {e3['spearman']:.3f}  top10 overlap = {e3['top10_overlap']}/10")
    near = e3["near_mask"]
    print(f"[3] candidates with a contact within 3 mm of a vertex: {int(near.sum())}/{len(near)}; "
          f"mean drop near = {e3['drop'][near].mean():.4f}, far = {e3['drop'][~near].mean():.4f}; "
          f"mean P(FC) near = {e3['pfc'][near].mean():.2f}, far = {e3['pfc'][~near].mean():.2f}")
    for label, i in (("nominal-best", e3["i_nom"]), ("robust-best", e3["i_rob"]), ("brittle", e3["i_brittle"])):
        print(f"[3] {label:12s} nominal={e3['nominal'][i]:.4f} (rank {e3['rank_nominal'][i]})  "
              f"robust={e3['robust'][i]:.4f} (rank {e3['rank_robust'][i]})  pfc={e3['pfc'][i]:.2f}  "
              f"vertex dist = {e3['vdist'][i] * 1000:.1f} mm")
    for name in ("nominal_best", "brittle"):
        c = e3["curves"][name]
        print(f"[3] {name}: cone angles = {tuple(round(float(v), 2) for v in tilt_angles(c['arcs']))}")
        print("    sigma(mm) " + " ".join(f"{s*1000:5.1f}" for s in e3["sigmas"]))
        print("    P(FC)     " + " ".join(f"{p:5.2f}" for p in c["pfc"]))
        print("    E[eps]    " + " ".join(f"{e:5.3f}" for e in c["eps"]))

    e4 = exp4_linearization()
    for k, v in e4["res"].items():
        print(f"[4] {k:11s} eps(m) = " + " ".join(f"{m}:{e:.4f}" for m, e in zip(e4["ms"], v)))
    print(f"[4] eps reference cone (m=64) = {e4['e_true']:.4f}")
    print("[4] two-finger soft eps vs gamma(m): " + ", ".join(f"{g}:{v:.4f}" for g, v in zip(e4["gammas"], e4["soft"])))
    print("[4] cos(pi/m)      = " + " ".join(f"{m}:{c:.4f}" for m, c in zip(e4["ms"], e4["inscribed"])))

    plot_setup_and_mu(e2)
    plot_sensitivity(e3)
    plot_linearization(e4)


if __name__ == "__main__":
    main()
