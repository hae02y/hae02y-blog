"""처음 만나는 로보틱스 8장 — SLAM 실험

1) 로그 오즈 점유 격자: 시뮬레이션 방에서 레이저 스캔을 모아 지도를 만든다.
2) ICP: 2D 스캔 정렬을 좋은/나쁜 초기 오차에서 point-to-point, point-to-plane으로 비교한다.
3) 포즈 그래프 최적화: SE(2) Gauss-Newton으로 오도메트리 드리프트를 루프 클로저 하나로 바로잡는다.
4) 강건 커널: 잘못된 루프 클로저가 섞였을 때 L2와 Cauchy 커널을 비교한다.
5) 희소성과 주변화: 정보 행렬에서 포즈를 주변화하면 랜드마크 블록이 조밀해지는 것을 센다.
6) 궤적 평가와 불확실성: 3)과 같은 데이터로 ATE(정렬 전후)·RPE와 포즈별 주변 공분산을 계산한다.

실행: python experiment.py  (numpy, scipy, matplotlib 필요)
"""
from __future__ import annotations

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
from scipy.spatial import cKDTree

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

OUT = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."


# ---------------------------------------------------------------------------
# 공통: SE(2) 도구
# ---------------------------------------------------------------------------
def wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


def v2t(v):
    c, s = np.cos(v[2]), np.sin(v[2])
    return np.array([[c, -s, v[0]], [s, c, v[1]], [0, 0, 1.0]])


def t2v(T):
    return np.array([T[0, 2], T[1, 2], np.arctan2(T[1, 0], T[0, 0])])


def rot(th):
    c, s = np.cos(th), np.sin(th)
    return np.array([[c, -s], [s, c]])


# ---------------------------------------------------------------------------
# 1) 로그 오즈 점유 격자
# ---------------------------------------------------------------------------
WALLS = [
    # 바깥 방 10 x 8 m
    ((0, 0), (10, 0)), ((10, 0), (10, 8)), ((10, 8), (0, 8)), ((0, 8), (0, 0)),
    # 가운데 칸막이 (문 틈 1.5 m)
    ((5, 0), (5, 3.0)), ((5, 4.5), (5, 8)),
    # 상자 장애물
    ((2, 5), (3, 5)), ((3, 5), (3, 6)), ((3, 6), (2, 6)), ((2, 6), (2, 5)),
    ((7, 1.5), (8.5, 1.5)), ((8.5, 1.5), (8.5, 2.5)), ((8.5, 2.5), (7, 2.5)), ((7, 2.5), (7, 1.5)),
]


def ray_cast(p, th, max_r=6.0):
    """점 p에서 각도 th로 쏜 빔이 가장 먼저 맞는 벽까지 거리."""
    d = np.array([np.cos(th), np.sin(th)])
    best = max_r
    for a, b in WALLS:
        a, b = np.array(a, float), np.array(b, float)
        e = b - a
        M = np.array([[d[0], -e[0]], [d[1], -e[1]]])
        det = np.linalg.det(M)
        if abs(det) < 1e-12:
            continue
        r, u = np.linalg.solve(M, a - p)
        if r > 1e-6 and 0 <= u <= 1 and r < best:
            best = r
    return best


def simulate_scan(pose, n_beams, rng, sigma=0.03, max_r=6.0):
    angles = np.linspace(-np.pi, np.pi, n_beams, endpoint=False)
    ranges = np.array([ray_cast(pose[:2], pose[2] + a, max_r) for a in angles])
    hit = ranges < max_r - 1e-9
    ranges = ranges + rng.normal(0, sigma, size=ranges.shape) * hit
    return angles, ranges, hit


def occupancy_experiment(rng):
    res = 0.1
    # 원점을 -0.25로 두면 0.5 m 단위 벽이 칸 경계가 아니라 칸 중심을 지난다
    W, H = int(round(10.5 / res)), int(round(8.5 / res))
    origin = np.array([-0.25, -0.25])
    L = np.zeros((H, W))
    l_occ, l_free, l_min, l_max = 0.85, -0.4, -4.0, 4.0
    max_r = 6.0

    # 로봇 경로: 왼쪽 방을 돌고 문을 지나 오른쪽 방으로
    path = [(1.5, 1.5), (3.5, 1.5), (3.8, 3.5), (1.2, 3.8), (1.2, 7.0), (4.0, 7.0),
            (4.2, 3.75), (6.0, 3.75), (6.5, 6.5), (9.0, 6.5), (9.2, 4.0), (9.2, 0.8), (6.2, 0.8)]
    poses = []
    for (x0, y0), (x1, y1) in zip(path[:-1], path[1:]):
        for s in np.linspace(0, 1, 6, endpoint=False):
            poses.append((x0 + s * (x1 - x0), y0 + s * (y1 - y0), np.arctan2(y1 - y0, x1 - x0)))
    poses.append((*path[-1], 0.0))

    def to_cell(pt):
        c = np.floor((pt - origin) / res).astype(int)
        return c[1], c[0]  # (row, col)

    for pose in poses:
        p = np.array(pose[:2])
        angles, ranges, hit = simulate_scan(np.array(pose), 360, rng, max_r=max_r)
        for a, r, h in zip(angles, ranges, hit):
            d = np.array([np.cos(pose[2] + a), np.sin(pose[2] + a)])
            # 빔을 따라 해상도의 절반 간격으로 걸으며 빈 칸을 갱신 (같은 칸 중복 갱신 방지)
            visited = set()
            end_cell = to_cell(p + r * d)
            for s in np.arange(0, r, res / 2):
                c = to_cell(p + s * d)
                if c == end_cell or c in visited:
                    continue
                visited.add(c)
                if 0 <= c[0] < H and 0 <= c[1] < W:
                    L[c] += l_free
            if h and 0 <= end_cell[0] < H and 0 <= end_cell[1] < W:
                L[end_cell] += l_occ
        np.clip(L, l_min, l_max, out=L)

    # 참값 격자 (벽을 촘촘히 래스터화)
    gt = np.zeros((H, W), bool)
    for a, b in WALLS:
        for s in np.linspace(0, 1, 400):
            pt = np.array(a) + s * (np.array(b) - np.array(a))
            r_, c_ = to_cell(pt)
            if 0 <= r_ < H and 0 <= c_ < W:
                gt[r_, c_] = True

    P = 1 - 1 / (1 + np.exp(L))
    known = np.abs(L) > 1e-9
    pred_occ = P > 0.5
    acc = (pred_occ[known] == gt[known]).mean()
    # 벽 칸 중 관측돼 점유로 판정된 비율
    wall_recall = (pred_occ & gt).sum() / gt.sum()
    false_occ = (pred_occ & ~gt).sum()
    # 한 칸 이웃까지 허용한 판정 (경계 양자화 효과 분리)
    from scipy.ndimage import binary_dilation
    gt_d = binary_dilation(gt)
    pred_d = binary_dilation(pred_occ)
    false_occ_far = (pred_occ & ~gt_d).sum()
    wall_recall_tol = (pred_d & gt).sum() / gt.sum()
    print("[점유 격자]")
    print(f"  스캔 수 {len(poses)}, 빔/스캔 360, 격자 {H}x{W} ({res} m)")
    print(f"  관측된 칸 비율 {known.mean():.3f}, 관측 칸 정확도 {acc:.4f}")
    print(f"  벽 칸 재현율 {wall_recall:.3f}, 벽이 아닌데 점유로 판정된 칸 {false_occ} (점유 판정 칸 {pred_occ.sum()}, 참 벽 칸 {gt.sum()})")
    print(f"  한 칸 허용: 벽 재현율 {wall_recall_tol:.3f}, 벽에서 두 칸 이상 떨어진 거짓 점유 {false_occ_far}")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    ext = [origin[0], origin[0] + W * res, origin[1], origin[1] + H * res]
    axes[0].imshow(L, origin="lower", extent=ext, cmap="RdBu_r", vmin=-4, vmax=4)
    axes[0].set_title("로그 오즈 l (빨강=점유, 파랑=빈 공간)")
    xs = [q[0] for q in poses]; ys = [q[1] for q in poses]
    axes[0].plot(xs, ys, "k.-", ms=3, lw=0.8, label="로봇 경로")
    axes[0].legend(loc="upper right", fontsize=8)
    axes[1].imshow(P, origin="lower", extent=ext, cmap="gray_r", vmin=0, vmax=1)
    for a, b in WALLS:
        axes[1].plot([a[0], b[0]], [a[1], b[1]], color="#d9480f", lw=0.6, alpha=0.7)
    axes[1].set_title("점유 확률 p = 1 - 1/(1+e^l)  (주황선=참값 벽)")
    for ax in axes:
        ax.set_xlabel("x [m]"); ax.set_ylabel("y [m]"); ax.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(f"{OUT}/occupancy-grid.png", dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2) ICP
# ---------------------------------------------------------------------------
def make_scan_points(rng, n=600):
    """L자 복도 + 기둥 형태의 2D 점군 (비대칭 구조)."""
    segs = [((0, 0), (6, 0)), ((6, 0), (6, 2)), ((6, 2), (2, 2)), ((2, 2), (2, 5)),
            ((2, 5), (0, 5)), ((0, 5), (0, 0)), ((4, 0.6), (4.6, 0.6)), ((4.6, 0.6), (4.6, 1.2))]
    lens = np.array([np.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs])
    counts = np.maximum(5, (n * lens / lens.sum()).astype(int))
    pts = []
    for (a, b), k in zip(segs, counts):
        s = rng.uniform(0, 1, k)[:, None]
        pts.append(np.array(a) + s * (np.array(b) - np.array(a)))
    pts = np.vstack(pts)
    return pts - pts.mean(axis=0)


def normals_2d(Q, k=8):
    tree = cKDTree(Q)
    _, idx = tree.query(Q, k=k)
    N = np.zeros_like(Q)
    for i, nb in enumerate(idx):
        C = np.cov(Q[nb].T)
        w, v = np.linalg.eigh(C)
        N[i] = v[:, 0]
    return N


def icp(P, Q, mode="point", iters=40, x0=(0.0, 0.0, 0.0)):
    """P(소스)를 Q(타깃)에 맞추는 변환 x=(tx,ty,th). 반환: x, 반복별 RMSE."""
    tree = cKDTree(Q)
    Nq = normals_2d(Q) if mode == "plane" else None
    x = np.array(x0, float)
    hist = []
    for _ in range(iters):
        R = rot(x[2]); Pt = P @ R.T + x[:2]
        d, j = tree.query(Pt)
        hist.append(np.sqrt(np.mean(d ** 2)))
        Qm = Q[j]
        if mode == "point":
            # Arun/Umeyama 닫힌 해 (SVD)
            mp, mq = Pt.mean(0), Qm.mean(0)
            Hm = (Pt - mp).T @ (Qm - mq)
            U, _, Vt = np.linalg.svd(Hm)
            Rd = Vt.T @ U.T
            if np.linalg.det(Rd) < 0:
                Vt[1] *= -1; Rd = Vt.T @ U.T
            td = mq - Rd @ mp
        else:
            n = Nq[j]
            r = np.sum((Pt - Qm) * n, axis=1)
            # d(Rp)/dth ≈ [-py, px] (작은 각 선형화)
            J = np.column_stack([n[:, 0], n[:, 1], -Pt[:, 1] * n[:, 0] + Pt[:, 0] * n[:, 1]])
            dx = np.linalg.lstsq(J, -r, rcond=None)[0]
            Rd, td = rot(dx[2]), dx[:2]
        # 증분 합성: 새 변환 = (Rd, td) ∘ (R, t)
        T = np.eye(3); T[:2, :2] = Rd; T[:2, 2] = td
        x = t2v(T @ v2t(x))
    return x, np.array(hist)


def icp_experiment(rng):
    Q = make_scan_points(rng)
    cases = {"좋은 초기값 (10°, 0.3 m)": (np.deg2rad(10), np.array([0.3, -0.2])),
             "나쁜 초기값 (100°, 1.0 m)": (np.deg2rad(100), np.array([1.0, 0.6]))}
    print("[ICP]")
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.0))
    colors = {"point": "#1c7ed6", "plane": "#d9480f"}
    labels = {"point": "point-to-point", "plane": "point-to-plane"}
    for ci, (name, (th, t)) in enumerate(cases.items()):
        # 소스 = 타깃을 (th, t)의 역변환으로 옮기고 잡음 추가 → 정답 정렬은 (th, t)
        Rinv = rot(-th)
        P = (Q - t) @ Rinv.T + rng.normal(0, 0.01, Q.shape)
        P = P[rng.permutation(len(P))[: int(0.9 * len(P))]]  # 일부 점 누락
        ax = axes[ci]
        ax.scatter(Q[:, 0], Q[:, 1], s=2, c="#adb5bd", label="타깃")
        ax.scatter(P[:, 0], P[:, 1], s=2, c="#868e96", marker="x", alpha=0.4, label="소스(초기)")
        for mode in ("point", "plane"):
            x, hist = icp(P, Q, mode=mode)
            err_th = np.rad2deg(abs(wrap(x[2] - th)))
            err_t = np.linalg.norm(x[:2] - t)
            k_conv = int(np.argmax(hist < hist[-1] + 1e-4)) if len(hist) else -1
            print(f"  {name} / {labels[mode]}: 최종 RMSE {hist[-1]:.4f} m, 회전 오차 {err_th:.2f}°, "
                  f"이동 오차 {err_t:.3f} m, 수렴 반복 {k_conv}")
            Pa = P @ rot(x[2]).T + x[:2]
            ax.scatter(Pa[:, 0], Pa[:, 1], s=2, c=colors[mode], alpha=0.6, label=f"{labels[mode]} 결과")
            axes[2].semilogy(hist, color=colors[mode], ls="-" if ci == 0 else "--",
                             label=f"{labels[mode]} · {'좋은' if ci == 0 else '나쁜'} 초기값")
        ax.set_title(name); ax.set_aspect("equal"); ax.legend(fontsize=7, markerscale=4, loc="lower left")
    axes[2].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    axes[2].yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    axes[2].set_title("반복별 최근접점 RMSE"); axes[2].set_xlabel("반복"); axes[2].set_ylabel("RMSE [m]")
    axes[2].legend(fontsize=7); axes[2].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(f"{OUT}/icp-initial-guess.png", dpi=130)
    plt.close(fig)

    # 초기 회전 오차를 훑으며 성공률 측정
    print("  초기 회전 오차별 성공률 (이동 0.3 m 고정, 20회, 성공=회전 오차<1°, 이동 오차<0.05 m)")
    for deg in (10, 30, 45, 60, 75, 90):
        ok = {"point": 0, "plane": 0}
        for trial in range(20):
            th = np.deg2rad(deg) * (1 if trial % 2 == 0 else -1)
            ang = rng.uniform(0, 2 * np.pi)
            t = 0.3 * np.array([np.cos(ang), np.sin(ang)])
            P = (Q - t) @ rot(-th).T + rng.normal(0, 0.01, Q.shape)
            for mode in ok:
                x, _ = icp(P, Q, mode=mode)
                if abs(wrap(x[2] - th)) < np.deg2rad(1) and np.linalg.norm(x[:2] - t) < 0.05:
                    ok[mode] += 1
        print(f"    {deg:3d}°: point-to-point {ok['point']}/20, point-to-plane {ok['plane']}/20")


# ---------------------------------------------------------------------------
# 3) 포즈 그래프 최적화 (SE(2) Gauss-Newton)
# ---------------------------------------------------------------------------
def edge_error_jac(xi, xj, z):
    """Grisetti et al. 튜토리얼의 2D 오차와 해석적 자코비안."""
    Ri, ti = rot(xi[2]), xi[:2]
    Rz, tz = rot(z[2]), z[:2]
    dRi = np.array([[-np.sin(xi[2]), -np.cos(xi[2])], [np.cos(xi[2]), -np.sin(xi[2])]])
    e = np.zeros(3)
    e[:2] = Rz.T @ (Ri.T @ (xj[:2] - ti) - tz)
    e[2] = wrap(xj[2] - xi[2] - z[2])
    A = np.zeros((3, 3)); B = np.zeros((3, 3))
    A[:2, :2] = -Rz.T @ Ri.T
    A[:2, 2] = Rz.T @ dRi.T @ (xj[:2] - ti)
    A[2, 2] = -1
    B[:2, :2] = Rz.T @ Ri.T
    B[2, 2] = 1
    return e, A, B


def optimize_pose_graph(X0, edges, iters=20, kernel=None, c=1.0, verbose_name=None):
    X = X0.copy()
    n = len(X)
    chi_hist = []
    for it in range(iters):
        Hm = np.zeros((3 * n, 3 * n)); b = np.zeros(3 * n)
        chi = 0.0
        for (i, j, z, Om) in edges:
            e, A, B = edge_error_jac(X[i], X[j], z)
            s2 = float(e @ Om @ e)
            chi += s2
            w = 1.0
            if kernel == "cauchy":
                w = 1.0 / (1.0 + s2 / c ** 2)
            elif kernel == "huber":
                s = np.sqrt(s2); w = 1.0 if s <= c else c / s
            Ow = w * Om
            si, sj = slice(3 * i, 3 * i + 3), slice(3 * j, 3 * j + 3)
            Hm[si, si] += A.T @ Ow @ A; Hm[si, sj] += A.T @ Ow @ B
            Hm[sj, si] += B.T @ Ow @ A; Hm[sj, sj] += B.T @ Ow @ B
            b[si] += A.T @ Ow @ e; b[sj] += B.T @ Ow @ e
        chi_hist.append(chi)
        Hm[:3, :3] += np.eye(3) * 1e6  # 첫 포즈 고정 (게이지 자유도 제거)
        dx = np.linalg.solve(Hm, -b)
        X = X + dx.reshape(-1, 3)
        X[:, 2] = wrap(X[:, 2])
        if np.linalg.norm(dx) < 1e-8:
            break
    return X, chi_hist, Hm


def ate(X, Xgt):
    return np.sqrt(np.mean(np.sum((X[:, :2] - Xgt[:, :2]) ** 2, axis=1)))


def square_trajectory(n_side, laps=1, side=10.0):
    """한 변 side m 정사각형을 반시계로 도는 참값 포즈."""
    poses = [np.array([0.0, 0.0, 0.0])]
    step = side / n_side
    for _ in range(laps):
        for k in range(4):
            for s in range(n_side):
                p = poses[-1].copy()
                if s == n_side - 1:
                    # 변 끝에서 이동 후 90° 회전
                    p[:2] += step * np.array([np.cos(p[2]), np.sin(p[2])])
                    p[2] = wrap(p[2] + np.pi / 2)
                else:
                    p[:2] += step * np.array([np.cos(p[2]), np.sin(p[2])])
                poses.append(p)
    return np.array(poses[:-1])


def relative(xi, xj):
    return t2v(np.linalg.inv(v2t(xi)) @ v2t(xj))


def compose(xi, z):
    return t2v(v2t(xi) @ v2t(z))


def build_odometry(Xgt, rng, sig=(0.05, 0.05, np.deg2rad(1.0))):
    sig = np.array(sig)
    Om = np.diag(1 / sig ** 2)
    edges, X0 = [], [Xgt[0].copy()]
    for i in range(len(Xgt) - 1):
        z = relative(Xgt[i], Xgt[i + 1]) + rng.normal(0, sig)
        edges.append((i, i + 1, z, Om))
        X0.append(compose(X0[-1], z))
    return edges, np.array(X0), Om


def pose_graph_experiment(rng):
    Xgt = square_trajectory(n_side=25, laps=1)  # 100 포즈
    n = len(Xgt)
    edges, X0, Om = build_odometry(Xgt, rng)
    # 루프 클로저: 마지막 포즈 → 첫 포즈 (스캔 매칭이 준 관측이라고 가정, 잡음 동일)
    z_lc = relative(Xgt[-1], Xgt[0]) + rng.normal(0, [0.05, 0.05, np.deg2rad(1.0)])
    edges_lc = edges + [(n - 1, 0, z_lc, Om)]
    X, chi, Hm = optimize_pose_graph(X0, edges_lc)
    print("[포즈 그래프]")
    print(f"  포즈 {n}개, 오도메트리 간선 {len(edges)}개, 루프 클로저 1개")
    print(f"  ATE: 오도메트리 적분 {ate(X0, Xgt):.3f} m → 최적화 후 {ate(X, Xgt):.3f} m")
    print(f"  끝점 오차: {np.linalg.norm(X0[-1, :2] - Xgt[-1, :2]):.3f} m → {np.linalg.norm(X[-1, :2] - Xgt[-1, :2]):.3f} m")
    print(f"  chi2 반복: " + ", ".join(f"{c:.1f}" for c in chi[:6]))
    nz_blocks = sum(np.any(np.abs(Hm[3 * i:3 * i + 3, 3 * j:3 * j + 3]) > 1e-12)
                    for i in range(n) for j in range(n))
    print(f"  H 0이 아닌 3x3 블록 {nz_blocks}개 (= 2x간선 {2 * len(edges_lc)} + 노드 {n} = {2 * len(edges_lc) + n}), "
          f"전체 {n * n}블록 중 {nz_blocks / n / n * 100:.1f}%")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    ax = axes[0]
    ax.plot(Xgt[:, 0], Xgt[:, 1], color="#adb5bd", lw=3, label="참값")
    ax.plot(X0[:, 0], X0[:, 1], color="#d9480f", lw=1.2, ls="--", label=f"오도메트리만 (ATE {ate(X0, Xgt):.2f} m)")
    ax.plot(X[:, 0], X[:, 1], color="#1c7ed6", lw=1.4, label=f"루프 클로저 후 (ATE {ate(X, Xgt):.2f} m)")
    ax.plot([X0[-1, 0], X0[0, 0]], [X0[-1, 1], X0[0, 1]], "k:", lw=1, label="루프 클로저 간선")
    ax.set_aspect("equal"); ax.set_title("SE(2) 포즈 그래프 최적화"); ax.legend(fontsize=8)
    ax.set_xlabel("x [m]"); ax.set_ylabel("y [m]")
    ax = axes[1]
    Hb = np.abs(Hm).reshape(n, 3, n, 3).max(axis=(1, 3)) > 1e-12
    ax.spy(Hb, markersize=2.0, color="#1c7ed6")
    ax.set_title(f"정보 행렬 H의 비영 3x3 블록 ({n}x{n} 블록)")
    ax.text(0.5, -0.08, "대각선 띠 = 오도메트리, 모서리 = 루프 클로저", transform=ax.transAxes,
            ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig(f"{OUT}/pose-graph-loop-closure.png", dpi=130)
    plt.close(fig)
    return Xgt


def robust_experiment(rng):
    Xgt = square_trajectory(n_side=20, laps=2)  # 160 포즈, 두 바퀴
    n = len(Xgt)
    edges, X0, Om = build_odometry(Xgt, rng)
    lap = 80
    lc = []
    for j in range(lap + 5, n, 10):  # 두 번째 바퀴에서 첫 바퀴 같은 자리로 참 루프 클로저 8개
        i = j - lap
        z = relative(Xgt[j], Xgt[i]) + rng.normal(0, [0.05, 0.05, np.deg2rad(1.0)])
        lc.append((j, i, z, Om))
    # 잘못된 루프 클로저 2개: 서로 다른 곳을 "같은 곳"이라고 판정 (perceptual aliasing)
    wrong = [(120, 10, np.array([0.0, 0.0, 0.0]), Om), (150, 45, np.array([0.0, 0.0, 0.0]), Om)]
    print("[강건 커널] 포즈 160개, 참 루프 클로저 8개 + 잘못된 루프 클로저 2개")
    print(f"  오도메트리만: ATE {ate(X0, Xgt):.3f} m")
    res = {}
    Xc, _, _ = optimize_pose_graph(X0, edges + lc, iters=30)
    print(f"  참 클로저만, L2: ATE {ate(Xc, Xgt):.3f} m")
    res["참 클로저만 · L2"] = Xc
    for kernel, c in ((None, 1.0), ("huber", 3.0), ("cauchy", 3.0)):
        Xr, chi, _ = optimize_pose_graph(X0, edges + lc + wrong, iters=30, kernel=kernel, c=c)
        name = {None: "L2", "huber": "Huber", "cauchy": "Cauchy"}[kernel]
        print(f"  잘못된 클로저 포함, {name}{'' if kernel is None else f' (c={c})'}: ATE {ate(Xr, Xgt):.3f} m")
        res[f"잘못된 클로저 포함 · {name}"] = Xr
    # Cauchy를 L2 해(참 클로저 일부만으로 만든 초기값이 아님)에서 출발시키지 않고 오도메트리에서 출발시켰다는 점에 유의
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.0), sharex=True, sharey=True)
    for ax, (name, Xr) in zip(axes, res.items()):
        ax.plot(Xgt[:, 0], Xgt[:, 1], color="#adb5bd", lw=3)
        ax.plot(Xr[:, 0], Xr[:, 1], color="#1c7ed6", lw=1.1)
        if "잘못된" in name:
            for (i, j, _, _) in wrong:
                ax.plot([Xgt[i, 0], Xgt[j, 0]], [Xgt[i, 1], Xgt[j, 1]], color="#d9480f", ls=":", lw=1.2)
        ax.set_title(f"{name}\nATE {ate(Xr, Xgt):.2f} m", fontsize=10)
        ax.set_aspect("equal")
    axes[0].set_ylabel("y [m]")
    fig.text(0.5, 0.01, "회색=참값, 파랑=추정, 주황 점선=잘못된 루프 클로저가 잇는 두 포즈(참값 위치)", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(f"{OUT}/robust-kernel.png", dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 5) 희소성과 주변화
# ---------------------------------------------------------------------------
def marginalization_experiment(rng):
    """선형 2D 위치 모델: 포즈 30개, 랜드마크 20개. 정보 행렬에서 포즈를 지우면?"""
    n_p, n_l = 30, 20
    t = np.linspace(0, 2 * np.pi, n_p, endpoint=False)
    P = np.column_stack([6 * np.cos(t), 4 * np.sin(t)])
    Lm = rng.uniform([-8, -6], [8, 6], size=(n_l, 2))
    dim = 2 * (n_p + n_l)
    Hm = np.zeros((dim, dim))

    def add(i, j, w):  # 상대 측정 x_j - x_i, 정보 w
        si, sj = slice(2 * i, 2 * i + 2), slice(2 * j, 2 * j + 2)
        I = np.eye(2) * w
        Hm[si, si] += I; Hm[sj, sj] += I; Hm[si, sj] -= I; Hm[sj, si] -= I

    Hm[:2, :2] += np.eye(2) * 1e4
    for i in range(n_p - 1):
        add(i, i + 1, 100.0)
    obs = 0
    for i in range(n_p):
        for k in range(n_l):
            if np.linalg.norm(P[i] - Lm[k]) < 4.0:
                add(i, n_p + k, 25.0); obs += 1
    def nz(M):  # 2x2 블록 단위 비영 블록 비율
        b = np.abs(M).reshape(M.shape[0] // 2, 2, M.shape[1] // 2, 2).max(axis=(1, 3))
        return (b > 1e-9).mean()
    Hpp = Hm[: 2 * n_p, : 2 * n_p]; Hpl = Hm[: 2 * n_p, 2 * n_p:]; Hll = Hm[2 * n_p:, 2 * n_p:]
    Hll_marg = Hll - Hpl.T @ np.linalg.solve(Hpp, Hpl)
    Sigma = np.linalg.inv(Hm)
    print("[주변화와 희소성]")
    print(f"  포즈 {n_p}, 랜드마크 {n_l}, 관측 {obs}")
    print(f"  전체 정보 행렬 비영 블록 비율 {nz(Hm):.3f}, 공분산(역행렬) 비영 블록 비율 {nz(Sigma):.3f}")
    print(f"  랜드마크 블록: 주변화 전 {nz(Hll):.3f} → 포즈 전부 주변화 후 {nz(Hll_marg):.3f}")

    blk = lambda M: np.abs(M).reshape(M.shape[0] // 2, 2, M.shape[1] // 2, 2).max(axis=(1, 3)) > 1e-9
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6))
    axes[0].spy(blk(Hm), markersize=2.5, color="#1c7ed6")
    axes[0].axhline(n_p - 0.5, color="#d9480f", lw=0.8); axes[0].axvline(n_p - 0.5, color="#d9480f", lw=0.8)
    axes[0].set_title(f"전체 정보 행렬 H (2x2 블록 {nz(Hm) * 100:.0f}% 비영)\n왼쪽 위=포즈, 오른쪽 아래=랜드마크", fontsize=10)
    axes[1].spy(blk(Hll_marg), markersize=5, color="#d9480f")
    axes[1].set_title(f"포즈를 주변화한 랜드마크 정보\n({nz(Hll_marg) * 100:.0f}% 비영, 주변화 전 {nz(Hll) * 100:.0f}%)", fontsize=10)
    axes[2].spy(blk(Sigma), markersize=2.5, color="#495057")
    axes[2].set_title(f"공분산 Σ = H의 역행렬\n({nz(Sigma) * 100:.0f}% 비영, EKF가 들고 다니는 것)", fontsize=10)
    fig.tight_layout()
    fig.savefig(f"{OUT}/marginalization-fill-in.png", dpi=130)
    plt.close(fig)

# ---------------------------------------------------------------------------
# 6) 궤적 평가(ATE 정렬, RPE)와 주변 공분산 복원
# ---------------------------------------------------------------------------
def align_se2(X, Xgt):
    """Umeyama/Horn 방식의 강체 정렬(스케일 없음): Xgt ~ R X + t 가 되도록."""
    P, Q = X[:, :2], Xgt[:, :2]
    mp, mq = P.mean(0), Q.mean(0)
    U, _, Vt = np.linalg.svd((P - mp).T @ (Q - mq))
    D = np.diag([1.0, np.sign(np.linalg.det(Vt.T @ U.T))])
    R = Vt.T @ D @ U.T
    t = mq - R @ mp
    th = np.arctan2(R[1, 0], R[0, 0])
    Y = X.copy()
    Y[:, :2] = (R @ P.T).T + t
    Y[:, 2] = wrap(X[:, 2] + th)
    return Y


def rpe(X, Xgt, delta):
    errs = []
    for i in range(len(X) - delta):
        d_est = relative(X[i], X[i + delta])
        d_gt = relative(Xgt[i], Xgt[i + delta])
        e = relative(d_gt, d_est)
        errs.append(np.hypot(e[0], e[1]))
    return float(np.sqrt(np.mean(np.square(errs))))


def evaluation_experiment(rng):
    """pose_graph_experiment와 같은 시드로 같은 데이터를 다시 만든다."""
    Xgt = square_trajectory(n_side=25, laps=1)
    n = len(Xgt)
    edges, X0, Om = build_odometry(Xgt, rng)
    z_lc = relative(Xgt[-1], Xgt[0]) + rng.normal(0, [0.05, 0.05, np.deg2rad(1.0)])
    edges_lc = edges + [(n - 1, 0, z_lc, Om)]
    X, _, H_lc = optimize_pose_graph(X0, edges_lc)
    _, _, H_od = optimize_pose_graph(X0, edges, iters=1)   # 오도메트리만: 해는 X0 그대로
    print("[궤적 평가와 불확실성]")
    for name, Y in [("오도메트리 적분", X0), ("루프 클로저 후", X)]:
        print(f"  {name}: ATE(정렬 없음) {ate(Y, Xgt):.3f} m, ATE(SE(2) 정렬) {ate(align_se2(Y, Xgt), Xgt):.3f} m, "
              f"RPE(1스텝) {rpe(Y, Xgt, 1):.4f} m, RPE(25스텝=한 변) {rpe(Y, Xgt, 25):.3f} m")
    S_lc, S_od = np.linalg.inv(H_lc), np.linalg.inv(H_od)
    sig = lambda S, k: float(np.sqrt(np.trace(S[3 * k:3 * k + 2, 3 * k:3 * k + 2])))
    ks = [0, 25, 50, 75, 99]
    print("  포즈별 위치 표준편차 [m] (H 역행렬의 2x2 대각 블록):")
    print("    포즈       " + "  ".join(f"{k:6d}" for k in ks))
    print("    오도메트리 " + "  ".join(f"{sig(S_od, k):6.3f}" for k in ks))
    print("    루프 후    " + "  ".join(f"{sig(S_lc, k):6.3f}" for k in ks))



if __name__ == "__main__":
    occupancy_experiment(np.random.default_rng(0))
    icp_experiment(np.random.default_rng(1))
    pose_graph_experiment(np.random.default_rng(2))
    robust_experiment(np.random.default_rng(3))
    marginalization_experiment(np.random.default_rng(4))
    evaluation_experiment(np.random.default_rng(2))
