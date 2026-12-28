"""처음 만나는 로보틱스 5장 실험: 2링크 팔 동역학.

1. 라그랑주 닫힌 해와 RNEA 비교
2. 질량행렬 성질(대칭·양정치)과 Mdot - 2C 반대칭 수치 검사
3. CRBA와 단위 벡터법으로 만든 질량행렬 비교
4. 적분기(명시적 오일러, 반암시적 오일러, 운동량 형식 심플렉틱 오일러, RK4)별 에너지 드리프트
5. n링크 평면 팔에서 RNEA·CRBA·순동역학 계산 시간 스케일링
6. 선형 회귀로 동역학 파라미터 식별

실행: python experiment.py  (numpy, matplotlib 필요)
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, NullFormatter

plt.rcParams["font.family"] = ["Apple SD Gothic Neo", "DejaVu Sans"]
plt.rcParams["mathtext.fontset"] = "dejavusans"
plt.rcParams["axes.unicode_minus"] = False

OUT = Path(__file__).resolve().parent
G = 9.81
RNG = np.random.default_rng(0)


# ---------------------------------------------------------------------------
# 1. 2링크 팔: 라그랑주 방정식에서 얻은 닫힌 해
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Arm2:
    m1: float = 1.0
    m2: float = 1.0
    l1: float = 1.0
    l2: float = 1.0
    lc1: float = 0.5
    lc2: float = 0.5

    @property
    def I1(self) -> float:  # 질량중심 기준 관성모멘트 (가는 막대)
        return self.m1 * self.l1**2 / 12

    @property
    def I2(self) -> float:
        return self.m2 * self.l2**2 / 12

    def theta(self) -> np.ndarray:
        """동역학이 선형으로 의존하는 기저 파라미터 5개."""
        return np.array([
            self.m1 * self.lc1**2 + self.m2 * self.l1**2 + self.I1,
            self.m2 * self.lc2**2 + self.I2,
            self.m2 * self.l1 * self.lc2,
            self.m1 * self.lc1 + self.m2 * self.l1,
            self.m2 * self.lc2,
        ])


def mass_matrix(a: Arm2, q: np.ndarray) -> np.ndarray:
    t1, t2, t3, _, _ = a.theta()
    c2 = np.cos(q[1])
    return np.array([[t1 + t2 + 2 * t3 * c2, t2 + t3 * c2],
                     [t2 + t3 * c2, t2]])


def coriolis(a: Arm2, q: np.ndarray, qd: np.ndarray) -> np.ndarray:
    """크리스토펠 기호로 만든 C(q, qd). 이 선택에서 Mdot - 2C가 반대칭이다."""
    h = -a.theta()[2] * np.sin(q[1])
    return np.array([[h * qd[1], h * (qd[0] + qd[1])],
                     [-h * qd[0], 0.0]])


def gravity(a: Arm2, q: np.ndarray) -> np.ndarray:
    _, _, _, t4, t5 = a.theta()
    c1, c12 = np.cos(q[0]), np.cos(q[0] + q[1])
    return np.array([G * (t4 * c1 + t5 * c12), G * t5 * c12])


def inverse_dynamics_closed(a: Arm2, q, qd, qdd) -> np.ndarray:
    return mass_matrix(a, q) @ qdd + coriolis(a, q, qd) @ qd + gravity(a, q)


def energy(a: Arm2, q, qd) -> float:
    _, _, _, t4, t5 = a.theta()
    kin = 0.5 * qd @ mass_matrix(a, q) @ qd
    pot = G * (t4 * np.sin(q[0]) + t5 * np.sin(q[0] + q[1]))
    return float(kin + pot)


# ---------------------------------------------------------------------------
# 2. n링크 평면 팔: RNEA, CRBA (일반 알고리즘)
# ---------------------------------------------------------------------------
def plain_log_ticks(ax) -> None:
    """로그 축 눈금을 mathtext 대신 일반 문자열로 (한글 글꼴의 마이너스 기호 누락 회피)."""
    fmt = FuncFormatter(lambda v, _: f"{v:g}")
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(fmt)
        axis.set_minor_formatter(NullFormatter())


def cross2(u: np.ndarray, v: np.ndarray) -> float:
    return float(u[0] * v[1] - u[1] * v[0])


def perp(u: np.ndarray) -> np.ndarray:
    """z축 단위 각속도와 u의 외적: e_z x u."""
    return np.array([-u[1], u[0]])


@dataclass
class Chain:
    m: np.ndarray
    l: np.ndarray
    lc: np.ndarray
    I: np.ndarray  # 질량중심 기준

    @staticmethod
    def from_arm2(a: Arm2) -> "Chain":
        return Chain(np.array([a.m1, a.m2]), np.array([a.l1, a.l2]),
                     np.array([a.lc1, a.lc2]), np.array([a.I1, a.I2]))

    @staticmethod
    def uniform(n: int) -> "Chain":
        m = np.full(n, 1.0)
        l = np.full(n, 1.0 / n)
        return Chain(m, l, l / 2, m * l**2 / 12)


def rnea(ch: Chain, q, qd, qdd, g: float = G) -> np.ndarray:
    """재귀 뉴턴-오일러: 바깥 방향으로 속도·가속도, 안쪽 방향으로 힘. O(n)."""
    n = len(q)
    phi = np.cumsum(q)
    w = np.cumsum(qd)
    al = np.cumsum(qdd)
    a_joint = np.array([0.0, g])  # 중력을 베이스의 위쪽 가속도로 바꾸는 트릭
    r = np.empty((n, 2))
    rc = np.empty((n, 2))
    ac = np.empty((n, 2))
    for i in range(n):  # 순방향 패스
        u = np.array([np.cos(phi[i]), np.sin(phi[i])])
        r[i] = ch.l[i] * u
        rc[i] = ch.lc[i] * u
        ac[i] = a_joint + al[i] * perp(rc[i]) - w[i] ** 2 * rc[i]
        a_joint = a_joint + al[i] * perp(r[i]) - w[i] ** 2 * r[i]
    tau = np.empty(n)
    f_next = np.zeros(2)
    n_next = 0.0
    for i in range(n - 1, -1, -1):  # 역방향 패스
        f_i = f_next + ch.m[i] * ac[i]
        n_i = (n_next + ch.I[i] * al[i] + cross2(rc[i], ch.m[i] * ac[i])
               + cross2(r[i], f_next))
        tau[i] = n_i
        f_next, n_next = f_i, n_i
    return tau


def mass_matrix_unit(ch: Chain, q) -> np.ndarray:
    """단위 벡터법: RNEA를 n번 호출 (g=0, qd=0, qdd=e_j). O(n^2)."""
    n = len(q)
    z = np.zeros(n)
    return np.column_stack([rnea(ch, q, z, np.eye(n)[j], g=0.0) for j in range(n)])


def crba(ch: Chain, q) -> np.ndarray:
    """합성 강체 알고리즘(평면 회전 관절). 합성 관성은 O(n), 원소 채우기는 O(n^2)."""
    n = len(q)
    phi = np.cumsum(q)
    u = np.column_stack([np.cos(phi), np.sin(phi)])
    p = np.vstack([np.zeros(2), np.cumsum(ch.l[:, None] * u, axis=0)])[:n]  # 관절 위치
    com = p + ch.lc[:, None] * u
    # 링크 j..n-1 합성체: 질량, 질량중심, 원점 기준 관성(평행축 정리로 누적)
    Mc = np.zeros(n)
    Sc = np.zeros((n, 2))  # 질량 * 질량중심
    Jo = np.zeros(n)       # 원점 기준 관성모멘트
    acc_m, acc_s, acc_j = 0.0, np.zeros(2), 0.0
    for j in range(n - 1, -1, -1):
        acc_m += ch.m[j]
        acc_s = acc_s + ch.m[j] * com[j]
        acc_j += ch.I[j] + ch.m[j] * com[j] @ com[j]
        Mc[j], Sc[j], Jo[j] = acc_m, acc_s, acc_j
    M = np.zeros((n, n))
    for j in range(n):
        cj = Sc[j] / Mc[j]
        # 관절 j 기준 합성 관성
        Ij = Jo[j] - Mc[j] * cj @ cj + Mc[j] * (cj - p[j]) @ (cj - p[j])
        force = Mc[j] * perp(cj - p[j])  # qdd_j = 1일 때 합성체의 관성력
        for i in range(j + 1):
            M[i, j] = Ij + cross2(p[j] - p[i], force)
            M[j, i] = M[i, j]
    return M


def forward_dynamics(ch: Chain, q, qd, tau) -> np.ndarray:
    """CRBA + RNEA(편향 항) + 촐레스키. ABA는 같은 일을 O(n)에 한다."""
    M = crba(ch, q)
    bias = rnea(ch, q, qd, np.zeros(len(q)))
    L = np.linalg.cholesky(M)
    y = np.linalg.solve(L, tau - bias)
    return np.linalg.solve(L.T, y)


# ---------------------------------------------------------------------------
# 실험
# ---------------------------------------------------------------------------
def check_rnea_vs_closed(a: Arm2) -> None:
    ch = Chain.from_arm2(a)
    errs, errs_m = [], []
    for _ in range(1000):
        q, qd, qdd = RNG.uniform(-np.pi, np.pi, 2), RNG.normal(0, 3, 2), RNG.normal(0, 5, 2)
        errs.append(np.max(np.abs(rnea(ch, q, qd, qdd) - inverse_dynamics_closed(a, q, qd, qdd))))
        errs_m.append(np.max(np.abs(crba(ch, q) - mass_matrix(a, q))))
    print(f"[1] RNEA vs 닫힌 해 (1000 샘플): 최대 오차 {max(errs):.2e} N·m")
    print(f"[1] CRBA vs 닫힌 해 M(q): 최대 오차 {max(errs_m):.2e}")


def check_properties(a: Arm2) -> None:
    q2 = np.linspace(-np.pi, np.pi, 721)
    eig = np.array([np.linalg.eigvalsh(mass_matrix(a, np.array([0.0, t]))) for t in q2])
    print(f"[2] M(q) 고윳값 범위: 최소 {eig[:, 0].min():.4f}, 최대 {eig[:, 1].max():.4f}"
          f" (q2=0에서 {eig[360, 0]:.4f}, {eig[360, 1]:.4f})")
    sym_err, skew_err, quad_err, wrong_quad = 0.0, 0.0, 0.0, 0.0
    eps = 1e-6
    for _ in range(1000):
        q, qd = RNG.uniform(-np.pi, np.pi, 2), RNG.normal(0, 3, 2)
        Mdot = (mass_matrix(a, q + eps * qd) - mass_matrix(a, q - eps * qd)) / (2 * eps)
        N = Mdot - 2 * coriolis(a, q, qd)
        x = RNG.normal(size=2)
        sym_err = max(sym_err, np.abs(mass_matrix(a, q) - mass_matrix(a, q).T).max())
        skew_err = max(skew_err, np.abs(N + N.T).max())
        quad_err = max(quad_err, abs(x @ N @ x))
        # 같은 C(q,qd)qd를 주지만 크리스토펠 형태가 아닌 C': 첫 행을 [2h qd2, h qd2]로
        h = -a.theta()[2] * np.sin(q[1])
        C_alt = np.array([[2 * h * qd[1], h * qd[1]], [-h * qd[0], 0.0]])
        assert np.allclose(C_alt @ qd, coriolis(a, q, qd) @ qd)
        N_alt = Mdot - 2 * C_alt
        wrong_quad = max(wrong_quad, abs(x @ N_alt @ x))
    print(f"[2] max|M-M^T| = {sym_err:.2e}, max|N+N^T| = {skew_err:.2e}, max|x^T N x| = {quad_err:.2e}")
    print(f"[2] 크리스토펠이 아닌 C'로 만든 N': max|x^T N' x| = {wrong_quad:.2f}")


def check_crba_scaling() -> None:
    ch = Chain.uniform(12)
    q = RNG.uniform(-1, 1, 12)
    d = np.abs(crba(ch, q) - mass_matrix_unit(ch, q)).max()
    print(f"[3] 12링크: CRBA vs 단위 벡터법 M 최대 차이 {d:.2e}")
    qd, tau = RNG.normal(size=12), RNG.normal(size=12)
    qdd = forward_dynamics(ch, q, qd, tau)
    print(f"[3] 12링크: 순동역학 후 RNEA로 되돌린 토크 오차 {np.abs(rnea(ch, q, qd, qdd) - tau).max():.2e}")


def timing_plot() -> None:
    ns = [2, 4, 8, 16, 32, 64]
    res = {"RNEA (역동역학)": [], "단위 벡터법 M (RNEA n회)": [], "CRBA (M)": [],
           "순동역학 (CRBA+촐레스키)": []}
    for n in ns:
        ch = Chain.uniform(n)
        q, qd, qdd = RNG.normal(size=n), RNG.normal(size=n), RNG.normal(size=n)
        funcs = [lambda: rnea(ch, q, qd, qdd), lambda: mass_matrix_unit(ch, q),
                 lambda: crba(ch, q), lambda: forward_dynamics(ch, q, qd, qdd)]
        for key, f in zip(res, funcs):
            t0 = time.perf_counter()
            f()
            reps = max(3, int(0.05 / max(time.perf_counter() - t0, 1e-6)))
            ts = []
            for _ in range(7):
                t0 = time.perf_counter()
                for _ in range(reps):
                    f()
                ts.append((time.perf_counter() - t0) / reps)
            res[key].append(min(ts) * 1e3)  # 7회 중 최솟값: 잡음이 가장 적은 측정
    print("[5] 계산 시간(ms, 순수 파이썬, 이 실행 기준)")
    for key, v in res.items():
        print("    " + key + ": " + ", ".join(f"n={n}:{t:.3f}" for n, t in zip(ns, v)))
        slope = np.polyfit(np.log(ns[2:]), np.log(v[2:]), 1)[0]
        print(f"      n=8..64 로그 기울기 {slope:.2f}")
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for key, v in res.items():
        ax.loglog(ns, v, marker="o", label=key)
    ref = np.array(ns, float)
    ax.loglog(ns, res["RNEA (역동역학)"][0] * ref / ns[0], "k:", lw=1, label="기울기 1 기준선")
    ax.loglog(ns, res["CRBA (M)"][0] * (ref / ns[0]) ** 2, "k--", lw=1, label="기울기 2 기준선")
    plain_log_ticks(ax)
    ax.set_xticks(ns)
    ax.set_xlabel("링크 수 n")
    ax.set_ylabel("1회 계산 시간 (ms)")
    ax.set_title("n링크 평면 팔: 알고리즘별 계산 시간")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "chart-dynamics-complexity.png", dpi=150)
    plt.close(fig)


def accel(a: Arm2, q, qd, tau=np.zeros(2)) -> np.ndarray:
    return np.linalg.solve(mass_matrix(a, q), tau - coriolis(a, q, qd) @ qd - gravity(a, q))


def dH_dq(a: Arm2, q, v) -> np.ndarray:
    """H(q,p) = p^T M(q)^-1 p / 2 + V(q)의 q 편미분, v = M^-1 p로 표현."""
    t3 = a.theta()[2]
    s2 = np.sin(q[1])
    dM2 = np.array([[-2 * t3 * s2, -t3 * s2], [-t3 * s2, 0.0]])  # dM/dq2
    # d/dq (p^T M^-1 p / 2) = -v^T (dM/dq) v / 2, dV/dq = 중력 항 g(q)
    return gravity(a, q) - 0.5 * np.array([0.0, v @ dM2 @ v])


def step(method: str, a: Arm2, q, qd, dt):
    if method == "explicit":
        return q + dt * qd, qd + dt * accel(a, q, qd)
    if method == "semi":
        qd_new = qd + dt * accel(a, q, qd)
        return q + dt * qd_new, qd_new
    if method == "symp":
        # 정준 운동량 p = M(q) qd 위의 심플렉틱 오일러. H가 q, p에 섞여 있어 p_{k+1}이 암시적이다.
        p0 = mass_matrix(a, q) @ qd
        p_new = p0.copy()
        for _ in range(50):  # 고정점 반복
            v = np.linalg.solve(mass_matrix(a, q), p_new)
            p_next = p0 - dt * dH_dq(a, q, v)
            if np.max(np.abs(p_next - p_new)) < 1e-13:
                p_new = p_next
                break
            p_new = p_next
        q_new = q + dt * np.linalg.solve(mass_matrix(a, q), p_new)
        return q_new, np.linalg.solve(mass_matrix(a, q_new), p_new)  # p를 보존해 속도로 되돌림
    # rk4
    def f(x):
        return np.concatenate([x[2:], accel(a, x[:2], x[2:])])
    x = np.concatenate([q, qd])
    k1 = f(x)
    k2 = f(x + dt / 2 * k1)
    k3 = f(x + dt / 2 * k2)
    k4 = f(x + dt * k3)
    x = x + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
    return x[:2], x[2:]


def simulate(method: str, a: Arm2, dt: float, T: float):
    q, qd = np.array([0.0, 0.0]), np.zeros(2)  # 수평으로 편 채 놓는다
    n = int(round(T / dt))
    E = np.empty(n + 1)
    E[0] = energy(a, q, qd)
    for k in range(n):
        q, qd = step(method, a, q, qd, dt)
        E[k + 1] = energy(a, q, qd)
        if not np.isfinite(E[k + 1]) or abs(E[k + 1]) > 1e6:
            E[k + 1:] = np.nan
            break
    return np.arange(n + 1) * dt, E


def energy_plots(a: Arm2) -> None:
    names = {"explicit": "명시적 오일러", "semi": "반암시적 오일러(속도 형식)",
             "symp": "심플렉틱 오일러(운동량 형식)", "rk4": "RK4"}
    colors = ["tab:red", "tab:blue", "tab:purple", "tab:green"]
    T = 10.0
    scale = abs(energy(a, np.array([-np.pi / 2, 0.0]), np.zeros(2)) - energy(a, np.zeros(2), np.zeros(2)))
    print(f"[4] 에너지 척도(수평 대비 아래로 늘어뜨린 자세의 위치에너지 차) = {scale:.3f} J")
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    T_long = 60.0
    print(f"[4] dt=1ms, {T_long:g}초 장기 실행")
    for m, c in zip(names, colors):
        t, E = simulate(m, a, 0.001, T_long)
        dE = E - E[0]
        print(f"    {names[m]}: 최대 |ΔE| {np.nanmax(np.abs(dE)):.3g} J, 마지막 ΔE {dE[-1]:.3g} J,"
              f" 50~60초 평균 ΔE {np.nanmean(dE[t >= 50]):.3g} J")
        ax.plot(t, dE, color=c, lw=1, label=f"{names[m]} (dt=1 ms)")
    ax.set_xlabel("시간 (s)")
    ax.set_ylabel("에너지 변화 E(t) - E(0) (J)")
    ax.set_title("마찰 없는 2링크 팔 자유 낙하: 적분기별 에너지 드리프트")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "chart-energy-drift.png", dpi=150)
    plt.close(fig)

    dts = [0.02, 0.01, 0.005, 0.002, 0.001, 0.0005]
    fig, ax = plt.subplots(figsize=(7, 4.5))
    print("[4] 10초 동안 최대 |E(t)-E(0)| (J)")
    for m, c in zip(names, colors):
        errs = []
        finals = []
        for dt in dts:
            _, E = simulate(m, a, dt, T)
            errs.append(np.nanmax(np.abs(E - E[0])) if np.all(np.isfinite(E)) else np.nan)
            finals.append(E[-1] - E[0])
        print(f"    {names[m]}: " + ", ".join(f"dt={dt*1e3:g}ms:{e:.3g}" for dt, e in zip(dts, errs)))
        print(f"      마지막 시점 E(T)-E(0): " + ", ".join(f"{f:.3g}" for f in finals))
        ax.loglog(np.array(dts) * 1e3, errs, marker="o", color=c, label=names[m])
    plain_log_ticks(ax)
    ax.set_xticks(np.array(dts) * 1e3)
    ax.set_xlabel("시간 간격 dt (ms)")
    ax.set_ylabel("10초 동안 최대 |E(t) - E(0)| (J)")
    ax.set_title("시간 간격에 따른 에너지 오차")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "chart-energy-vs-dt.png", dpi=150)
    plt.close(fig)


def regressor(q, qd, qdd) -> np.ndarray:
    """tau = Y(q, qd, qdd) [theta; 마찰 4개]. 마찰: 관절별 점성 b, 쿨롱 fc."""
    c1, c2, s2, c12 = np.cos(q[0]), np.cos(q[1]), np.sin(q[1]), np.cos(q[0] + q[1])
    y1 = [qdd[0], qdd[0] + qdd[1], c2 * (2 * qdd[0] + qdd[1]) - s2 * (qd[1] ** 2 + 2 * qd[0] * qd[1]),
          G * c1, G * c12, qd[0], np.sign(qd[0]), 0.0, 0.0]
    y2 = [0.0, qdd[0] + qdd[1], c2 * qdd[0] + s2 * qd[0] ** 2, 0.0, G * c12, 0.0, 0.0, qd[1], np.sign(qd[1])]
    return np.array([y1, y2])


def identification(a: Arm2) -> None:
    fric = np.array([0.3, 0.2, 0.2, 0.1])  # b1, fc1, b2, fc2 (가정한 참값)
    true = np.concatenate([a.theta(), fric])
    # 해석적 미분이 가능한 여러 주파수 사인 합 여기 궤적
    t = np.arange(0, 20, 0.01)
    freqs = np.array([0.1, 0.25, 0.4])
    amp = np.array([[0.8, 0.4, 0.2], [1.0, 0.5, 0.3]])
    w = 2 * np.pi * freqs
    q = np.stack([amp[j] @ np.sin(np.outer(w, t)) for j in range(2)], axis=1)
    qd = np.stack([(amp[j] * w) @ np.cos(np.outer(w, t)) for j in range(2)], axis=1)
    qdd = np.stack([-(amp[j] * w**2) @ np.sin(np.outer(w, t)) for j in range(2)], axis=1)
    Y = np.vstack([regressor(q[k], qd[k], qdd[k]) for k in range(len(t))])
    tau = Y @ true
    print(f"[6] 회귀 행렬 {Y.shape}, 조건수 {np.linalg.cond(Y):.1f}")
    labels = ["θ1", "θ2", "θ3", "θ4", "θ5", "b1", "fc1", "b2", "fc2"]
    for sigma in [0.05, 0.5]:
        noisy = tau + RNG.normal(0, sigma, tau.shape)
        est, *_ = np.linalg.lstsq(Y, noisy, rcond=None)
        rel = np.abs(est - true) / np.abs(true) * 100
        print(f"    토크 잡음 σ={sigma} N·m: " + ", ".join(f"{l}={e:.3f}({r:.1f}%)" for l, e, r in zip(labels, est, rel)))
    print("    참값: " + ", ".join(f"{l}={v:.4f}" for l, v in zip(labels, true)))
    # 여기가 빈약한 궤적: 한 주파수, 작은 진폭
    qs = np.stack([0.1 * np.sin(w[0] * t), 0.1 * np.sin(w[0] * t)], axis=1)
    qds = np.stack([0.1 * w[0] * np.cos(w[0] * t)] * 2, axis=1)
    qdds = np.stack([-0.1 * w[0] ** 2 * np.sin(w[0] * t)] * 2, axis=1)
    Ys = np.vstack([regressor(qs[k], qds[k], qdds[k]) for k in range(len(t))])
    print(f"    빈약한 여기 궤적(진폭 0.1 rad, 단일 0.1 Hz)의 조건수 {np.linalg.cond(Ys):.1f}")
    noisy = Ys @ true + RNG.normal(0, 0.05, len(t) * 2)
    est, *_ = np.linalg.lstsq(Ys, noisy, rcond=None)
    print("    그때 추정(σ=0.05): " + ", ".join(f"{l}={e:.3f}" for l, e in zip(labels, est)))
    tau_s = Ys @ true
    print(f"    같은 궤적 토크 재현: 참 토크 RMS {np.sqrt(np.mean(tau_s**2)):.3f} N·m,"
          f" 추정 모델 오차 RMS {np.sqrt(np.mean((Ys @ est - tau_s)**2)):.4f} N·m")
    print(f"    추정 M22 = θ2 = {est[1]:.3f} (음수면 M(q)는 어떤 자세에서도 양정치가 아니다)")


def main() -> None:
    a = Arm2()
    print("θ =", np.round(a.theta(), 4))
    check_rnea_vs_closed(a)
    check_properties(a)
    check_crba_scaling()
    energy_plots(a)
    timing_plot()
    identification(a)


if __name__ == "__main__":
    main()
