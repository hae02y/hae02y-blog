"""처음 만나는 로보틱스 15장 — 카메라와 3D 인식 실험

1) Zhang 보정: 합성 체커보드를 여러 시점에서 찍고 호모그래피 -> 닫힌 해 -> LM 정제 순으로 내부 파라미터를 추정한다.
   시점 수에 따른 오차와 퇴화 배치(평행 이동만 한 보드)를 확인한다.
2) PnP: 선형 DLT 해와 SE(3) Gauss-Newton 정제의 자세 오차를 픽셀 잡음에 따라 비교하고, 이상치가 섞였을 때 RANSAC을 본다.
3) 손-눈 보정 AX=XB: Park-Martin 방법으로 그리퍼-카메라 변환을 추정하고, 자세 쌍 수와 회전 폭의 영향을 본다.
4) 스테레오 깊이: 시차 잡음이 깊이 오차로 바뀌는 Z^2/(f b) 관계를 몬테카를로로 확인한다.
5) 법선 추정: PCA 법선의 이웃 수 k에 따른 정확도를 평면과 모서리에서 비교한다.

실행: python experiment.py  (numpy, scipy, matplotlib 필요)
"""
from __future__ import annotations

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, NullFormatter
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as Rot

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

def plain_log(ax, axis="y"):
    """로그 축 눈금을 10^-1 대신 0.1처럼 적는다 (한글 글꼴의 마이너스 기호 문제 회피)."""
    fmt = FuncFormatter(lambda v, _: f"{v:g}")
    if axis in ("y", "both"):
        ax.yaxis.set_major_formatter(fmt)
        ax.yaxis.set_minor_formatter(NullFormatter())
    if axis in ("x", "both"):
        ax.xaxis.set_major_formatter(fmt)
        ax.xaxis.set_minor_formatter(NullFormatter())


OUT = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."


# ---------------------------------------------------------------------------
# 공통: SO(3)/SE(3) 도구 (2장 기호를 따른다)
# ---------------------------------------------------------------------------
def hat(w):
    return np.array([[0, -w[2], w[1]], [w[2], 0, -w[0]], [-w[1], w[0], 0]])


def so3_exp(w):
    return Rot.from_rotvec(w).as_matrix()


def so3_log(R):
    return Rot.from_matrix(R).as_rotvec()


def se3_exp(xi):
    """xi = [rho, phi]. 2장의 V 행렬을 써서 SE(3) 지수 사상을 계산한다."""
    rho, phi = xi[:3], xi[3:]
    th = np.linalg.norm(phi)
    R = so3_exp(phi)
    if th < 1e-9:
        V = np.eye(3) + 0.5 * hat(phi)
    else:
        K = hat(phi)
        V = np.eye(3) + (1 - np.cos(th)) / th**2 * K + (th - np.sin(th)) / th**3 * K @ K
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = V @ rho
    return T


def make_T(R, t):
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    return T


def inv_T(T):
    R, t = T[:3, :3], T[:3, 3]
    return make_T(R.T, -R.T @ t)


def rot_err_deg(Ra, Rb):
    return np.degrees(np.linalg.norm(so3_log(Ra.T @ Rb)))


def nearest_rotation(M):
    U, _, Vt = np.linalg.svd(M)
    D = np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))])
    return U @ D @ Vt


# ---------------------------------------------------------------------------
# 카메라 모델: 핀홀 + 방사 왜곡(k1, k2)
# ---------------------------------------------------------------------------
def project(K, dist, R, t, X):
    """X: (N,3) 물체 좌표 -> (N,2) 픽셀. dist = (k1, k2)."""
    Xc = X @ R.T + t
    x = Xc[:, 0] / Xc[:, 2]
    y = Xc[:, 1] / Xc[:, 2]
    r2 = x * x + y * y
    f = 1 + dist[0] * r2 + dist[1] * r2 * r2
    xd, yd = x * f, y * f
    u = K[0, 0] * xd + K[0, 1] * yd + K[0, 2]
    v = K[1, 1] * yd + K[1, 2]
    return np.stack([u, v], axis=1)


W_IMG, H_IMG = 640, 480
K_TRUE = np.array([[800.0, 0.0, 322.0], [0.0, 790.0, 241.0], [0, 0, 1]])
DIST_TRUE = np.array([-0.25, 0.08])


def board_points(nx=9, ny=6, sq=0.025):
    gx, gy = np.meshgrid(np.arange(nx), np.arange(ny))
    P = np.stack([gx.ravel() * sq, gy.ravel() * sq, np.zeros(nx * ny)], axis=1)
    P[:, 0] -= (nx - 1) * sq / 2
    P[:, 1] -= (ny - 1) * sq / 2
    return P


def random_board_pose(rng, tilt_deg=35.0, spread=1.0):
    """보드를 카메라 앞 0.45~0.7 m에 두고 임의 축으로 최대 tilt_deg 기울인다.
    spread=1이면 보드가 화면 전체(가장자리 포함)에 흩어지고, 0이면 화면 중앙에만 놓인다."""
    for _ in range(200):
        axis = rng.normal(size=3)
        axis[2] *= 0.3
        axis /= np.linalg.norm(axis)
        ang = np.radians(rng.uniform(15, tilt_deg))
        R = so3_exp(axis * ang)
        t = np.array([rng.uniform(-0.13, 0.13) * spread, rng.uniform(-0.09, 0.09) * spread, rng.uniform(0.45, 0.7)])
        uv = project(K_TRUE, DIST_TRUE, R, t, board_points())
        if (uv[:, 0] > 5).all() and (uv[:, 0] < W_IMG - 5).all() and (uv[:, 1] > 5).all() and (uv[:, 1] < H_IMG - 5).all():
            return R, t
    raise RuntimeError("보드 자세를 찾지 못했다")


# ---------------------------------------------------------------------------
# 1) Zhang 보정
# ---------------------------------------------------------------------------
def homography_dlt(P2, uv):
    """평면 점 (x,y) -> 픽셀 (u,v) 호모그래피. 하틀리 정규화 DLT."""

    def norm_mat(p):
        c = p.mean(0)
        s = np.sqrt(2) / np.mean(np.linalg.norm(p - c, axis=1))
        return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]])

    Ta, Tb = norm_mat(P2), norm_mat(uv)
    a = (np.c_[P2, np.ones(len(P2))] @ Ta.T)
    b = (np.c_[uv, np.ones(len(uv))] @ Tb.T)
    rows = []
    for (x, y, _), (u, v, _) in zip(a, b):
        rows.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u])
        rows.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    _, _, Vt = np.linalg.svd(np.array(rows))
    Hn = Vt[-1].reshape(3, 3)
    H = np.linalg.inv(Tb) @ Hn @ Ta
    return H / H[2, 2]


def v_ij(H, i, j):
    h = H.T  # h[k] = k번째 열
    return np.array([
        h[i][0] * h[j][0],
        h[i][0] * h[j][1] + h[i][1] * h[j][0],
        h[i][1] * h[j][1],
        h[i][2] * h[j][0] + h[i][0] * h[j][2],
        h[i][2] * h[j][1] + h[i][1] * h[j][2],
        h[i][2] * h[j][2],
    ])


def build_V(Hs, zero_skew=False):
    rows = []
    for H in Hs:
        rows.append(v_ij(H, 0, 1))
        rows.append(v_ij(H, 0, 0) - v_ij(H, 1, 1))
    if zero_skew:
        rows.append([0, 1, 0, 0, 0, 0])
    return np.array(rows)


def zhang_closed_form(Hs):
    """Zhang 부록 B의 공식으로 B = A^-T A^-1 에서 내부 파라미터를 꺼낸다."""
    V = build_V(Hs, zero_skew=len(Hs) < 3)
    _, _, Vt = np.linalg.svd(V)
    b = Vt[-1]
    B11, B12, B22, B13, B23, B33 = b
    if B11 < 0:  # b의 부호는 임의이므로 양정치가 되도록 뒤집는다
        B11, B12, B22, B13, B23, B33 = -b
    den = B11 * B22 - B12**2
    v0 = (B12 * B13 - B11 * B23) / den
    lam = B33 - (B13**2 + v0 * (B12 * B13 - B11 * B23)) / B11
    alpha = np.sqrt(lam / B11)
    beta = np.sqrt(lam * B11 / den)
    gamma = -B12 * alpha**2 * beta / lam
    u0 = gamma * v0 / beta - B13 * alpha**2 / lam
    K = np.array([[alpha, gamma, u0], [0, beta, v0], [0, 0, 1]])
    if not np.all(np.isfinite(K)):
        return None
    exts = []
    Ki = np.linalg.inv(K)
    for H in Hs:
        h1, h2, h3 = H[:, 0], H[:, 1], H[:, 2]
        s = 1 / np.linalg.norm(Ki @ h1)
        r1, r2 = s * Ki @ h1, s * Ki @ h2
        t = s * Ki @ h3
        if t[2] < 0:
            r1, r2, t = -r1, -r2, -t
        R = nearest_rotation(np.c_[r1, r2, np.cross(r1, r2)])
        exts.append((R, t))
    return K, exts


def refine_lm(K0, exts0, P, obs, dist0=(0.0, 0.0)):
    """fx, fy, cx, cy, k1, k2와 시점별 rvec, t를 재투영 오차로 함께 정제한다 (skew=0 고정)."""
    n = len(obs)
    x0 = [K0[0, 0], K0[1, 1], K0[0, 2], K0[1, 2], dist0[0], dist0[1]]
    for R, t in exts0:
        x0 += list(so3_log(R)) + list(t)
    x0 = np.array(x0)

    def unpack(x):
        K = np.array([[x[0], 0, x[2]], [0, x[1], x[3]], [0, 0, 1]])
        return K, x[4:6], x[6:].reshape(n, 6)

    def resid(x):
        K, d, ex = unpack(x)
        r = [project(K, d, so3_exp(e[:3]), e[3:], P) - o for e, o in zip(ex, obs)]
        return np.concatenate(r).ravel()

    sol = least_squares(resid, x0, method="lm", x_scale="jac")
    K, d, ex = unpack(sol.x)
    rms = np.sqrt(np.mean(sol.fun.reshape(-1, 2) ** 2 * 2))  # 점당 픽셀 거리의 RMS
    return K, d, rms, sol.nfev


def reproj_rms(K, d, exts, P, obs):
    e = np.concatenate([project(K, d, R, t, P) - o for (R, t), o in zip(exts, obs)])
    return np.sqrt(np.mean(np.sum(e**2, axis=1)))


def run_zhang(rng, n_views, sigma=0.5, spread=1.0):
    P = board_points()
    obs, Hs = [], []
    for _ in range(n_views):
        R, t = random_board_pose(rng, spread=spread)
        uv = project(K_TRUE, DIST_TRUE, R, t, P) + rng.normal(scale=sigma, size=(len(P), 2))
        obs.append(uv)
        Hs.append(homography_dlt(P[:, :2], uv))
    cf = zhang_closed_form(Hs)
    if cf is None:
        return None
    K0, exts = cf
    rms0 = reproj_rms(K0, (0, 0), exts, P, obs)
    K1, d1, rms1, nfev = refine_lm(K0, exts, P, obs)
    return dict(K0=K0, K1=K1, d1=d1, rms0=rms0, rms1=rms1, nfev=nfev)


def exp_zhang(rng):
    print("[1] Zhang 보정 (참값 fx=800, fy=790, cx=322, cy=241, k1=-0.25, k2=0.08, 잡음 0.5 px)")
    views = [2, 3, 4, 5, 6, 8, 10, 15, 20]
    trials = 40
    stats = {k: [] for k in ["fx0", "fx1", "cx0", "cx1", "rms0", "rms1", "k1", "fail", "nfev"]}
    for n in views:
        fx0, fx1, cx0, cx1, r0, r1, k1s, nf = [], [], [], [], [], [], [], []
        fail = 0
        for _ in range(trials):
            r = run_zhang(rng, n)
            if r is None:
                fail += 1
                continue
            fx0.append(abs(r["K0"][0, 0] - 800) / 800 * 100)
            fx1.append(abs(r["K1"][0, 0] - 800) / 800 * 100)
            cx0.append(abs(r["K0"][0, 2] - 322))
            cx1.append(abs(r["K1"][0, 2] - 322))
            r0.append(r["rms0"])
            r1.append(r["rms1"])
            k1s.append(abs(r["d1"][0] - DIST_TRUE[0]))
            nf.append(r["nfev"])
        for k, v in zip(["fx0", "fx1", "cx0", "cx1", "rms0", "rms1", "k1", "nfev"], [fx0, fx1, cx0, cx1, r0, r1, k1s, nf]):
            stats[k].append(np.array(v))
        stats["fail"].append(fail)
        print(
            f"  시점 {n:2d}: 닫힌 해 fx 오차 중앙값 {np.median(fx0):6.2f}%, cx {np.median(cx0):6.2f}px, 재투영 RMS {np.median(r0):6.2f}px"
            f" | LM 후 fx {np.median(fx1):5.2f}%, cx {np.median(cx1):5.2f}px, k1 오차 {np.median(k1s):.4f}, RMS {np.median(r1):.3f}px"
            f" | 실패 {fail}/{trials}"
        )

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, a, b, lab in [(axes[0], "fx0", "fx1", "fx 상대 오차 (%)"), (axes[1], "cx0", "cx1", "cx 절대 오차 (px)")]:
        for key, name, c in [(a, "닫힌 해 (왜곡 무시)", "#c0504d"), (b, "LM 정제 (k1, k2 포함)", "#1f4e79")]:
            med = [np.median(s) for s in stats[key]]
            q1 = [np.percentile(s, 25) for s in stats[key]]
            q3 = [np.percentile(s, 75) for s in stats[key]]
            ax.plot(views, med, "o-", color=c, label=name)
            ax.fill_between(views, q1, q3, color=c, alpha=0.18)
        ax.set_yscale("log")
        plain_log(ax)
        ax.set_xlabel("보드 시점 수")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3, which="both")
        ax.legend()
    axes[0].set_title("초점거리 오차: 중앙값과 사분위 범위 (40회)")
    axes[1].set_title("주점 오차: 중앙값과 사분위 범위 (40회)")
    fig.tight_layout()
    fig.savefig(f"{OUT}/zhang-views-error.png", dpi=150)
    plt.close(fig)

    # 퇴화: 보드를 회전 없이 평행 이동만 한 세 시점
    P = board_points()
    R = so3_exp(np.radians([20, 0, 0]))
    Hs = []
    for dz in [0.5, 0.6, 0.7]:
        uv = project(K_TRUE, (0, 0), R, np.array([0, 0, dz]), P)
        Hs.append(homography_dlt(P[:, :2], uv))
    s_par = np.linalg.svd(build_V(Hs), compute_uv=False)
    Hs = []
    rng2 = np.random.default_rng(1)
    for _ in range(3):
        Rr, tr = random_board_pose(rng2)
        Hs.append(homography_dlt(P[:, :2], project(K_TRUE, (0, 0), Rr, tr, P)))
    s_gen = np.linalg.svd(build_V(Hs), compute_uv=False)
    # 화면 범위: 보드를 중앙에만 둘 때와 화면 전체에 흩을 때 (시점 10)
    for sp, name in [(0.0, "중앙에만"), (1.0, "화면 전체")]:
        k1e, cxe, fxe = [], [], []
        for _ in range(trials):
            r = run_zhang(rng, 10, spread=sp)
            if r is None:
                continue
            k1e.append(abs(r["d1"][0] - DIST_TRUE[0]))
            cxe.append(abs(r["K1"][0, 2] - 322))
            fxe.append(abs(r["K1"][0, 0] - 800) / 800 * 100)
        print(f"  범위 비교(시점 10, LM 후) 보드 {name}: fx {np.median(fxe):.2f}%, cx {np.median(cxe):.2f}px, k1 오차 {np.median(k1e):.4f}")

    print("  퇴화 검사: V(6x6)의 특이값 (최댓값으로 정규화)")
    print("    평행한 세 보드 :", " ".join(f"{s:.1e}" for s in s_par / s_par[0]))
    print("    기울기 다른 세 보드:", " ".join(f"{s:.1e}" for s in s_gen / s_gen[0]))
    return stats


# ---------------------------------------------------------------------------
# 2) PnP: DLT vs SE(3) Gauss-Newton, RANSAC
# ---------------------------------------------------------------------------
K_PNP = np.array([[800.0, 0, 320], [0, 800.0, 240], [0, 0, 1]])


def pnp_dlt(X, uv, K):
    xn = (np.c_[uv, np.ones(len(uv))] @ np.linalg.inv(K).T)[:, :2]
    rows = []
    for (Xw, Yw, Zw), (x, y) in zip(X, xn):
        p = [Xw, Yw, Zw, 1]
        rows.append(p + [0, 0, 0, 0] + [-x * c for c in p])
        rows.append([0, 0, 0, 0] + p + [-y * c for c in p])
    _, _, Vt = np.linalg.svd(np.array(rows))
    Pm = Vt[-1].reshape(3, 4)
    M = Pm[:, :3]
    U, S, Vt2 = np.linalg.svd(M)
    scale = S.mean()
    R = U @ Vt2
    if np.linalg.det(R) < 0:
        R, scale = -R, -scale
    t = Pm[:, 3] / scale
    # 부호: 점들이 카메라 앞에 있어야 한다
    if np.mean((X @ R.T + t)[:, 2]) < 0:
        R, t = -R, -t
        R = nearest_rotation(R)
    return R, t


def pnp_gauss_newton(X, uv, K, R, t, iters=15, w=None):
    """왼쪽 섭동 T <- exp(xi) T 로 재투영 오차를 최소화한다."""
    T = make_T(R, t)
    fx, fy = K[0, 0], K[1, 1]
    for _ in range(iters):
        Pc = X @ T[:3, :3].T + T[:3, 3]
        x, y, z = Pc[:, 0], Pc[:, 1], Pc[:, 2]
        pred = np.stack([fx * x / z + K[0, 2], fy * y / z + K[1, 2]], axis=1)
        r = (pred - uv).ravel()
        J = np.zeros((2 * len(X), 6))
        for k in range(len(X)):
            dpi = np.array([[fx / z[k], 0, -fx * x[k] / z[k] ** 2], [0, fy / z[k], -fy * y[k] / z[k] ** 2]])
            dP = np.hstack([np.eye(3), -hat(Pc[k])])
            J[2 * k : 2 * k + 2] = dpi @ dP
        if w is not None:
            ww = np.repeat(w, 2)
            H, g = J.T @ (J * ww[:, None]), J.T @ (r * ww)
        else:
            H, g = J.T @ J, J.T @ r
        dx = -np.linalg.solve(H + 1e-9 * np.eye(6), g)
        T = se3_exp(dx) @ T
        if np.linalg.norm(dx) < 1e-10:
            break
    return T[:3, :3], T[:3, 3]


def pnp_ransac(X, uv, K, rng, iters=200, thr=3.0):
    best = None
    for _ in range(iters):
        idx = rng.choice(len(X), 6, replace=False)
        try:
            R, t = pnp_dlt(X[idx], uv[idx], K)
        except np.linalg.LinAlgError:
            continue
        e = np.linalg.norm(project(K, (0, 0), R, t, X) - uv, axis=1)
        inl = e < thr
        if best is None or inl.sum() > best.sum():
            best = inl
    R, t = pnp_dlt(X[best], uv[best], K)
    for _ in range(3):  # 정제한 자세로 인라이어를 다시 고르고 다시 정제한다
        R, t = pnp_gauss_newton(X[best], uv[best], K, R, t)
        best = np.linalg.norm(project(K, (0, 0), R, t, X) - uv, axis=1) < thr
    R, t = pnp_gauss_newton(X[best], uv[best], K, R, t)
    return R, t, best


def pnp_scene(rng, n):
    X = rng.uniform(-0.1, 0.1, size=(n, 3))  # 20 cm 상자 안의 물체 점
    R = so3_exp(rng.normal(size=3) * 0.6)
    t = np.array([rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05), rng.uniform(0.6, 1.0)])
    return X, R, t


def exp_pnp(rng):
    print("[2] PnP (f=800px, 물체 점은 20cm 상자, 거리 0.6~1.0m, 200회 중앙값)")
    noises = [0.25, 0.5, 1.0, 2.0, 4.0]
    res = {}
    for n in [8, 50]:
        res[n] = {"dlt_r": [], "gn_r": [], "dlt_t": [], "gn_t": []}
        for s in noises:
            dr, gr, dt, gt = [], [], [], []
            for _ in range(200):
                X, R, t = pnp_scene(rng, n)
                uv = project(K_PNP, (0, 0), R, t, X) + rng.normal(scale=s, size=(n, 2))
                R0, t0 = pnp_dlt(X, uv, K_PNP)
                R1, t1 = pnp_gauss_newton(X, uv, K_PNP, R0, t0)
                dr.append(rot_err_deg(R, R0))
                gr.append(rot_err_deg(R, R1))
                dt.append(np.linalg.norm(t - t0) * 1000)
                gt.append(np.linalg.norm(t - t1) * 1000)
            for k, v in zip(["dlt_r", "gn_r", "dlt_t", "gn_t"], [dr, gr, dt, gt]):
                res[n][k].append(np.median(v))
            print(
                f"  n={n:2d}, 잡음 {s:4.2f}px: DLT 회전 {np.median(dr):6.3f}°, 이동 {np.median(dt):6.2f}mm"
                f" | GN 정제 회전 {np.median(gr):6.3f}°, 이동 {np.median(gt):6.2f}mm"
            )

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for n, ls in [(8, "--"), (50, "-")]:
        axes[0].plot(noises, res[n]["dlt_r"], "o" + ls, color="#c0504d", label=f"DLT, n={n}")
        axes[0].plot(noises, res[n]["gn_r"], "s" + ls, color="#1f4e79", label=f"DLT + GN 정제, n={n}")
        axes[1].plot(noises, res[n]["dlt_t"], "o" + ls, color="#c0504d", label=f"DLT, n={n}")
        axes[1].plot(noises, res[n]["gn_t"], "s" + ls, color="#1f4e79", label=f"DLT + GN 정제, n={n}")
    for ax, lab in [(axes[0], "회전 오차 중앙값 (°)"), (axes[1], "이동 오차 중앙값 (mm)")]:
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks(noises)
        plain_log(ax, "both")
        ax.set_xlabel("픽셀 잡음 표준편차 (px)")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3, which="both")
        ax.legend(fontsize=9)
    axes[0].set_title("PnP 회전 오차 (200회 중앙값)")
    axes[1].set_title("PnP 이동 오차 (200회 중앙값)")
    fig.tight_layout()
    fig.savefig(f"{OUT}/pnp-noise-error.png", dpi=150)
    plt.close(fig)

    # 이상치 30%
    rr, rt, gr, gt, inl_ok = [], [], [], [], []
    for _ in range(100):
        X, R, t = pnp_scene(rng, 50)
        uv = project(K_PNP, (0, 0), R, t, X) + rng.normal(scale=1.0, size=(50, 2))
        out = rng.choice(50, 15, replace=False)
        uv[out] = rng.uniform([0, 0], [640, 480], size=(15, 2))
        R0, t0 = pnp_dlt(X, uv, K_PNP)
        R1, t1 = pnp_gauss_newton(X, uv, K_PNP, R0, t0)
        gr.append(rot_err_deg(R, R1))
        gt.append(np.linalg.norm(t - t1) * 1000)
        R2, t2, inl = pnp_ransac(X, uv, K_PNP, rng)
        rr.append(rot_err_deg(R, R2))
        rt.append(np.linalg.norm(t - t2) * 1000)
        mask = np.ones(50, bool)
        mask[out] = False
        inl_ok.append((inl == mask).mean())
    print(
        f"  이상치 30%(15/50), 잡음 1px, 100회: 전체 점 DLT+GN 회전 {np.median(gr):.2f}°, 이동 {np.median(gt):.1f}mm"
        f" | RANSAC(200회, 3px)+GN 회전 {np.median(rr):.3f}°, 이동 {np.median(rt):.2f}mm, 인라이어 판정 정확도 {np.mean(inl_ok)*100:.1f}%"
    )
    return res


# ---------------------------------------------------------------------------
# 3) 손-눈 보정 AX = XB (Park-Martin)
# ---------------------------------------------------------------------------
def park_martin(As, Bs):
    M = np.zeros((3, 3))
    for A, B in zip(As, Bs):
        a = so3_log(A[:3, :3])
        b = so3_log(B[:3, :3])
        M += np.outer(b, a)
    # Park-Martin의 R_X = (M^T M)^{-1/2} M^T 는 M이 rank 3일 때만 정의된다.
    # 같은 최소제곱 문제 min sum |alpha - R beta|^2 의 SVD 해(Kabsch)는 움직임 2개(rank 2)에서도 동작한다.
    U, _, Vt = np.linalg.svd(M)
    D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))])
    RX = Vt.T @ D @ U.T
    C = np.vstack([A[:3, :3] - np.eye(3) for A in As])
    d = np.concatenate([RX @ B[:3, 3] - A[:3, 3] for A, B in zip(As, Bs)])
    tX = np.linalg.lstsq(C, d, rcond=None)[0]
    return make_T(RX, tX), np.linalg.svd(M, compute_uv=False)


X_TRUE = make_T(so3_exp(np.radians([5, -10, 90])), np.array([0.05, -0.03, 0.08]))
T_BASE_TARGET = make_T(so3_exp(np.radians([180, 0, 0])), np.array([0.6, 0.0, 0.0]))


def hand_eye_trial(rng, n_stations, spread_deg, rot_noise_deg=0.1, trans_noise=0.001):
    center = make_T(so3_exp(np.radians([180, 0, 0])), np.array([0.55, 0.0, 0.45]))
    Tbg, Tct = [], []
    for _ in range(n_stations):
        dR = so3_exp(rng.normal(size=3) * np.radians(spread_deg) / np.sqrt(3))
        dt = rng.normal(size=3) * 0.05
        G = center @ make_T(dR, dt)
        C = inv_T(G @ X_TRUE) @ T_BASE_TARGET  # 카메라가 본 보드 자세
        noise = make_T(so3_exp(rng.normal(size=3) * np.radians(rot_noise_deg)), rng.normal(size=3) * trans_noise)
        Tbg.append(G)
        Tct.append(C @ noise)
    As, Bs = [], []
    for i in range(n_stations - 1):
        As.append(inv_T(Tbg[i + 1]) @ Tbg[i])
        Bs.append(Tct[i + 1] @ inv_T(Tct[i]))
    Xh, sv = park_martin(As, Bs)
    return rot_err_deg(X_TRUE[:3, :3], Xh[:3, :3]), np.linalg.norm(Xh[:3, 3] - X_TRUE[:3, 3]) * 1000, sv


def exp_hand_eye(rng):
    print("[3] 손-눈 보정 Park-Martin (카메라 자세 잡음 회전 0.1°, 이동 1mm, 200회 중앙값)")
    # 식 검증: 잡음 없이
    r, t, _ = hand_eye_trial(rng, 10, 30, rot_noise_deg=0.0, trans_noise=0.0)
    print(f"  잡음 0: 회전 오차 {r:.2e}°, 이동 오차 {t:.2e}mm")
    stations = [3, 4, 6, 8, 12, 16, 25]
    spreads = [5, 15, 40]
    res = {}
    for sp in spreads:
        res[sp] = ([], [])
        for n in stations:
            rs, ts = [], []
            for _ in range(200):
                r, t, _ = hand_eye_trial(rng, n, sp)
                rs.append(r)
                ts.append(t)
            res[sp][0].append(np.median(rs))
            res[sp][1].append(np.median(ts))
        print(
            f"  회전 폭 {sp:2d}°: "
            + ", ".join(f"{n}자세 {r_:.3f}°/{t_:.1f}mm" for n, r_, t_ in zip(stations, res[sp][0], res[sp][1]))
        )
    # 퇴화: 회전이 한 축으로만
    rng2 = np.random.default_rng(3)
    As, Bs = [], []
    center = make_T(so3_exp(np.radians([180, 0, 0])), np.array([0.55, 0.0, 0.45]))
    Ts = []
    for k in range(6):
        G = center @ make_T(so3_exp(np.array([0, 0, np.radians(10 * k)])), rng2.normal(size=3) * 0.05)
        Ts.append((G, inv_T(G @ X_TRUE) @ T_BASE_TARGET))
    for i in range(5):
        As.append(inv_T(Ts[i + 1][0]) @ Ts[i][0])
        Bs.append(Ts[i + 1][1] @ inv_T(Ts[i][1]))
    M = sum(np.outer(so3_log(B[:3, :3]), so3_log(A[:3, :3])) for A, B in zip(As, Bs))
    sv = np.linalg.svd(M, compute_uv=False)
    print("  퇴화 검사: 그리퍼가 한 축(z)으로만 돌 때 M의 특이값:", " ".join(f"{s:.1e}" for s in sv))

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    cols = {5: "#c0504d", 15: "#e69f00", 40: "#1f4e79"}
    for sp in spreads:
        axes[0].plot(stations, res[sp][0], "o-", color=cols[sp], label=f"회전 폭 {sp}°")
        axes[1].plot(stations, res[sp][1], "o-", color=cols[sp], label=f"회전 폭 {sp}°")
    for ax, lab in [(axes[0], "X 회전 오차 중앙값 (°)"), (axes[1], "X 이동 오차 중앙값 (mm)")]:
        ax.set_yscale("log")
        plain_log(ax)
        ax.set_xlabel("로봇 자세 수 (연속 쌍으로 움직임 수 = 자세 수 - 1)")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3, which="both")
        ax.legend()
    axes[0].set_title("손-눈 보정 회전 오차")
    axes[1].set_title("손-눈 보정 이동 오차")
    fig.tight_layout()
    fig.savefig(f"{OUT}/hand-eye-error.png", dpi=150)
    plt.close(fig)
    return res


# ---------------------------------------------------------------------------
# 4) 스테레오 깊이 오차
# ---------------------------------------------------------------------------
def exp_stereo(rng):
    print("[4] 스테레오 깊이 (f=700px, 시차 잡음 0.2px, 20000 표본)")
    f, sd = 700.0, 0.2
    Zs = np.geomspace(0.3, 10, 18)
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    cols = {0.06: "#c0504d", 0.12: "#e69f00", 0.30: "#1f4e79"}
    for b in [0.06, 0.12, 0.30]:
        mc, th = [], []
        for Z in Zs:
            d = f * b / Z + rng.normal(scale=sd, size=20000)
            d = d[d > 0]
            Zh = f * b / d
            mc.append(np.std(Zh))
            th.append(Z**2 / (f * b) * sd)
        ax.plot(Zs, th, "-", color=cols[b], alpha=0.7)
        ax.plot(Zs, mc, "o", color=cols[b], ms=4, label=f"기준선 {b*100:.0f}cm (점: 몬테카를로, 선: Z²σ/fb)")
        zmin = f * b / 128
        print(f"  b={b*100:4.0f}cm: Z=1m에서 σZ {1/(f*b)*sd*1000:6.2f}mm, Z=3m {9/(f*b)*sd*1000:6.1f}mm, Z=10m {100/(f*b)*sd*1000:7.1f}mm | 시차 탐색 128px일 때 최소 깊이 {zmin:.2f}m")
    # 편향: 1/d 의 비선형성
    b, Z = 0.06, 8.0
    d = f * b / Z + rng.normal(scale=sd, size=200000)
    d = d[d > 0]
    print(f"  편향 예: b=6cm, Z=8m에서 참 시차 {f*b/Z:.2f}px, 추정 깊이 평균 {np.mean(f*b/d):.3f}m, 중앙값 {np.median(f*b/d):.3f}m")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xticks([0.3, 0.5, 1, 2, 3, 5, 10])
    plain_log(ax, "both")
    ax.set_xlabel("깊이 Z (m)")
    ax.set_ylabel("깊이 표준편차 σZ (m)")
    ax.set_title("시차 잡음 0.2px가 만드는 깊이 오차 (f=700px)")
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(f"{OUT}/stereo-depth-error.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 5) PCA 법선
# ---------------------------------------------------------------------------
def pca_normals(P, k):
    tree = cKDTree(P)
    _, idx = tree.query(P, k=k)
    N = np.zeros_like(P)
    for i, nb in enumerate(idx):
        Q = P[nb] - P[nb].mean(0)
        _, _, Vt = np.linalg.svd(Q, full_matrices=False)
        N[i] = Vt[-1]
    return N


def exp_normals(rng):
    print("[5] PCA 법선 (점 간격 약 5mm, 깊이 잡음 2mm)")
    g = np.arange(0, 0.3, 0.005)
    gx, gy = np.meshgrid(g, g)
    floor = np.stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)], 1)
    wall = np.stack([gx.ravel(), np.zeros(gx.size), gy.ravel()], 1)
    P = np.vstack([floor, wall[wall[:, 2] > 0]])
    true_n = np.vstack([np.tile([0, 0, 1.0], (len(floor), 1)), np.tile([0, 1.0, 0], ((wall[:, 2] > 0).sum(), 1))])
    P = P + rng.normal(scale=0.002, size=P.shape)
    near_edge = (P[:, 1] < 0.02) & (P[:, 2] < 0.02)
    flat = ((P[:, 1] > 0.08) & (P[:, 2] < 0.005)) | ((P[:, 2] > 0.08) & (P[:, 1] < 0.005))
    for k in [5, 10, 20, 50, 100]:
        N = pca_normals(P, k)
        ang = np.degrees(np.arccos(np.clip(np.abs(np.sum(N * true_n, 1)), 0, 1)))
        print(f"  k={k:3d}: 평면 내부 오차 중앙값 {np.median(ang[flat]):5.2f}°, 모서리 2cm 이내 {np.median(ang[near_edge]):5.2f}°")


if __name__ == "__main__":
    exp_zhang(np.random.default_rng(15))
    exp_pnp(np.random.default_rng(16))
    exp_hand_eye(np.random.default_rng(17))
    exp_stereo(np.random.default_rng(18))
    exp_normals(np.random.default_rng(19))
