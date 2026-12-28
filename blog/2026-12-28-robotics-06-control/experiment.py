"""처음 만나는 로보틱스 6장 실험: 2링크 팔 제어.

1. 관절 PID vs PD+중력보상 vs 계산 토크 제어 (정확한 모델 / 틀린 모델)
2. 적분 와인드업: 토크 포화가 있을 때 PID와 anti-windup PID 비교
3. PD+중력보상 정지 제어에서 리아푸노프 함수 V(t)가 증가하지 않는지 수치 확인
4. 작업공간 관성 행렬 Lambda(q)가 자세에 따라 어떻게 바뀌는지
5. 벽 접촉: 강성이 다른 임피던스 제어의 접촉력 비교
6. Slotine-Li 적응 제어: 모르는 하중·마찰을 온라인으로 추정하며 추종

실행: python experiment.py  (numpy, matplotlib)
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

G = 9.81
DT = 0.001  # 1 kHz 제어 주기, 같은 간격으로 RK4 적분


@dataclass(frozen=True)
class Arm:
    """수직 평면의 2링크 팔. 링크는 균일 막대, 끝단에 점질량 payload."""

    m1: float = 2.0
    m2: float = 1.5
    l1: float = 0.5
    l2: float = 0.4
    payload: float = 0.0
    friction: float = 0.0  # 관절 점성 마찰 계수 [N m s/rad]

    def M(self, q: np.ndarray) -> np.ndarray:
        m1, m2, l1, l2, mp = self.m1, self.m2, self.l1, self.l2, self.payload
        lc1, lc2 = l1 / 2, l2 / 2
        i1, i2 = m1 * l1**2 / 12, m2 * l2**2 / 12
        c2 = np.cos(q[1])
        # payload는 링크2 끝(거리 l2)의 점질량으로 취급
        a = i1 + i2 + m1 * lc1**2 + m2 * (l1**2 + lc2**2 + 2 * l1 * lc2 * c2) \
            + mp * (l1**2 + l2**2 + 2 * l1 * l2 * c2)
        b = i2 + m2 * (lc2**2 + l1 * lc2 * c2) + mp * (l2**2 + l1 * l2 * c2)
        d = i2 + m2 * lc2**2 + mp * l2**2
        return np.array([[a, b], [b, d]])

    def h_coef(self) -> float:
        return self.m2 * self.l1 * self.l2 / 2 + self.payload * self.l1 * self.l2

    def C(self, q: np.ndarray, dq: np.ndarray) -> np.ndarray:
        """크리스토펠 기호로 만든 코리올리 행렬. dM - 2C 가 반대칭이 되는 선택."""
        h = -self.h_coef() * np.sin(q[1])
        return np.array([[h * dq[1], h * (dq[0] + dq[1])], [-h * dq[0], 0.0]])

    def g(self, q: np.ndarray) -> np.ndarray:
        m1, m2, l1, l2, mp = self.m1, self.m2, self.l1, self.l2, self.payload
        c1, c12 = np.cos(q[0]), np.cos(q[0] + q[1])
        g1 = (m1 * l1 / 2 + m2 * l1 + mp * l1) * G * c1 + (m2 * l2 / 2 + mp * l2) * G * c12
        g2 = (m2 * l2 / 2 + mp * l2) * G * c12
        return np.array([g1, g2])

    def fk(self, q: np.ndarray) -> np.ndarray:
        return np.array([
            self.l1 * np.cos(q[0]) + self.l2 * np.cos(q[0] + q[1]),
            self.l1 * np.sin(q[0]) + self.l2 * np.sin(q[0] + q[1]),
        ])

    def J(self, q: np.ndarray) -> np.ndarray:
        s1, c1 = np.sin(q[0]), np.cos(q[0])
        s12, c12 = np.sin(q[0] + q[1]), np.cos(q[0] + q[1])
        return np.array([
            [-self.l1 * s1 - self.l2 * s12, -self.l2 * s12],
            [self.l1 * c1 + self.l2 * c12, self.l2 * c12],
        ])

    def ddq(self, q, dq, tau, f_ext=np.zeros(2)):
        rhs = tau - self.C(q, dq) @ dq - self.g(q) - self.friction * dq + self.J(q).T @ f_ext
        return np.linalg.solve(self.M(q), rhs)


def rk4_step(arm: Arm, q, dq, tau, f_ext_fn=None):
    """토크는 한 주기 동안 고정(ZOH). 외력은 상태에 따라 다시 계산."""

    def f(x):
        qq, vv = x[:2], x[2:]
        fe = f_ext_fn(qq, vv) if f_ext_fn else np.zeros(2)
        return np.concatenate([vv, arm.ddq(qq, vv, tau, fe)])

    x = np.concatenate([q, dq])
    k1 = f(x)
    k2 = f(x + DT / 2 * k1)
    k3 = f(x + DT / 2 * k2)
    k4 = f(x + DT * k3)
    x = x + DT / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
    return x[:2], x[2:]


# ---------------------------------------------------------------- 1. 추종 실험
def reference(t: float):
    w = np.array([1.2, 1.8])
    amp = np.array([0.6, 0.8])
    q0 = np.array([-np.pi / 4, np.pi / 3])
    qd = q0 + amp * np.sin(w * t)
    dqd = amp * w * np.cos(w * t)
    ddqd = -amp * w**2 * np.sin(w * t)
    return qd, dqd, ddqd


TAU_MAX = np.array([60.0, 30.0])


def run_tracking(true_arm: Arm, model: Arm, ctrl: str, T: float = 6.0):
    # 독립 관절 PID: 관절마다 같은 구조, 모델 정보 없음
    kp, kd, ki = np.array([150.0, 60.0]), np.array([15.0, 6.0]), np.array([150.0, 60.0])
    wn, zeta = 20.0, 1.0  # 계산 토크: 오차 동역학 e'' + 2ζωn e' + ωn² e = 0
    ki_ctc = 2000.0       # ctc_i: 바깥 루프에 적분을 더한 계산 토크 (가속도 단위)
    q, dq = reference(0.0)[0].copy(), reference(0.0)[1].copy()
    integ = np.zeros(2)
    n = int(T / DT)
    ts, errs, taus = np.zeros(n), np.zeros((n, 2)), np.zeros((n, 2))
    for k in range(n):
        t = k * DT
        qd, dqd, ddqd = reference(t)
        e, de = qd - q, dqd - dq
        if ctrl == "pid":
            integ += e * DT
            tau = kp * e + kd * de + ki * integ
        elif ctrl == "pd_g":
            tau = kp * e + kd * de + model.g(q)
        elif ctrl == "ctc":
            v = ddqd + 2 * zeta * wn * de + wn**2 * e
            tau = model.M(q) @ v + model.C(q, dq) @ dq + model.g(q) + model.friction * dq
        elif ctrl == "ctc_i":
            integ += e * DT
            v = ddqd + 2 * zeta * wn * de + wn**2 * e + ki_ctc * integ
            tau = model.M(q) @ v + model.C(q, dq) @ dq + model.g(q) + model.friction * dq
        else:
            raise ValueError(ctrl)
        tau = np.clip(tau, -TAU_MAX, TAU_MAX)
        ts[k], errs[k], taus[k] = t, e, tau
        q, dq = rk4_step(true_arm, q, dq, tau)
    return ts, errs, taus


def rms_deg(errs, ts, t0=1.0):
    m = ts >= t0
    return np.degrees(np.sqrt(np.mean(errs[m] ** 2, axis=0)))


# ---------------------------------------------------------------- 2. 와인드업
def run_windup(anti_windup: bool, T: float = 5.0):
    """관성 J=0.5, 마찰 0.2인 단일 관절. 목표 1 rad 계단, 토크 한계 2 N m."""
    inertia, b, umax = 0.5, 0.2, 2.0
    kp, ki, kd = 40.0, 60.0, 4.0
    th, w, integ = 0.0, 0.0, 0.0
    n = int(T / DT)
    out = np.zeros((n, 3))
    for k in range(n):
        e = 1.0 - th
        de = -w  # 측정값 미분: 목표 계단에서 derivative kick 회피
        u_raw = kp * e + ki * integ + kd * de
        u = np.clip(u_raw, -umax, umax)
        if anti_windup:
            # 조건부 적분: 포화된 방향으로는 적분을 멈춘다
            if not ((u_raw > umax and e > 0) or (u_raw < -umax and e < 0)):
                integ += e * DT
        else:
            integ += e * DT
        acc = (u - b * w) / inertia
        w += acc * DT
        th += w * DT
        out[k] = (k * DT, th, integ)
    return out


# ---------------------------------------------------------------- 3. 리아푸노프
def run_lyapunov(T: float = 4.0):
    arm = Arm()
    kp, kd = np.diag([60.0, 40.0]), np.diag([8.0, 6.0])
    q, dq = np.array([0.3, 1.2]), np.zeros(2)
    qd = np.array([-0.8, 0.4])
    n = int(T / DT)
    V = np.zeros(n)
    for k in range(n):
        e = q - qd
        V[k] = 0.5 * dq @ arm.M(q) @ dq + 0.5 * e @ kp @ e
        tau = -kp @ e - kd @ dq + arm.g(q)
        q, dq = rk4_step(arm, q, dq, tau)
    return np.arange(n) * DT, V, q, qd


# ---------------------------------------------------------------- 5. 벽 접촉
WALL_X = 0.55
K_WALL, D_WALL = 20000.0, 50.0


def wall_force(arm: Arm):
    def f(q, dq):
        x = arm.fk(q)
        pen = x[0] - WALL_X
        if pen <= 0:
            return np.zeros(2)
        v = (arm.J(q) @ dq)[0]
        fx = -(K_WALL * pen + D_WALL * max(v, 0.0))  # 벽은 밀기만 한다
        return np.array([min(fx, 0.0), 0.0])
    return f


def run_impedance(k_stiff: float, T: float = 3.0):
    arm = Arm()
    fext = wall_force(arm)
    # 시작 자세: 손끝 (0.40, 0.30) 근처
    q = np.array([0.15, 1.35])
    dq = np.zeros(2)
    x0 = arm.fk(q)
    x_goal = np.array([WALL_X + 0.05, x0[1]])  # 목표가 벽 5 cm 안쪽
    Kx = np.diag([k_stiff, k_stiff])
    Dx = np.diag([2 * np.sqrt(k_stiff * 2.0), 2 * np.sqrt(k_stiff * 2.0)])  # 겉보기 질량 2kg 가정한 임계감쇠
    n = int(T / DT)
    out = np.zeros((n, 4))
    for k in range(n):
        t = k * DT
        s = min(t / 1.0, 1.0)
        s = 3 * s**2 - 2 * s**3  # 1초 동안 부드럽게 목표로 이동
        xd = x0 + s * (x_goal - x0)
        x, v = arm.fk(q), arm.J(q) @ dq
        F = Kx @ (xd - x) - Dx @ v
        tau = arm.J(q).T @ F + arm.g(q)
        tau = np.clip(tau, -TAU_MAX, TAU_MAX)
        out[k] = (t, x[0], -fext(q, dq)[0], float(np.any(np.abs(tau) >= TAU_MAX - 1e-9)))
        q, dq = rk4_step(arm, q, dq, tau, fext)
    return out


# ---------------------------------------------------------------- 6. 적응 제어
def regressor(q, dq, dqr, ddqr):
    """Y(q, dq, dqr, ddqr): 모르는 파라미터 pi = (payload, friction)에 대한 회귀 행렬.

    동역학은 payload에 선형이므로 payload=1, 0 차이로 열을 만든다.
    M(q) ddqr + C(q, dq) dqr + g(q) + b dqr = Y0 + Y @ pi
    """
    a1, a0 = Arm(payload=1.0), Arm(payload=0.0)
    y_mp = (a1.M(q) - a0.M(q)) @ ddqr + (a1.C(q, dq) - a0.C(q, dq)) @ dqr + (a1.g(q) - a0.g(q))
    y_b = dqr
    return np.column_stack([y_mp, y_b])


def run_adaptive(true_arm: Arm, adapt: bool, T: float = 6.0):
    """Slotine-Li 적응 제어. 명목 모델은 payload 0, 마찰 0에서 출발."""
    nominal = Arm()
    lam = 20.0 * np.eye(2)                 # 슬라이딩 변수 s = de + lam e 의 수렴 속도
    kd = np.diag([40.0, 8.0])              # 토크 단위 감쇠 (s 에 대한 게인)
    gamma_inv = np.diag([2.0, 1.0])        # 적응 이득 Gamma^-1
    q, dq = reference(0.0)[0].copy(), reference(0.0)[1].copy()
    pi_hat = np.zeros(2)
    n = int(T / DT)
    ts, errs, pis, taus = np.zeros(n), np.zeros((n, 2)), np.zeros((n, 2)), np.zeros((n, 2))
    for k in range(n):
        t = k * DT
        qd, dqd, ddqd = reference(t)
        e, de = qd - q, dqd - dq
        dqr = dqd + lam @ e                # 기준 속도
        ddqr = ddqd + lam @ de
        s = dqr - dq                       # = de + lam e
        Y = regressor(q, dq, dqr, ddqr)
        tau = nominal.M(q) @ ddqr + nominal.C(q, dq) @ dqr + nominal.g(q) + Y @ pi_hat + kd @ s
        tau = np.clip(tau, -TAU_MAX, TAU_MAX)
        if adapt:
            pi_hat = pi_hat + DT * (gamma_inv @ Y.T @ s)
        ts[k], errs[k], pis[k], taus[k] = t, e, pi_hat, tau
        q, dq = rk4_step(true_arm, q, dq, tau)
    return ts, errs, pis, taus


def run_xd(t: float) -> float:
    arm = Arm()
    x0 = arm.fk(np.array([0.15, 1.35]))[0]
    s = min(t / 1.0, 1.0)
    s = 3 * s**2 - 2 * s**3
    return x0 + s * (WALL_X + 0.05 - x0)


def main():
    np.random.seed(0)  # 난수는 쓰지 않지만 재현성을 위해 고정
    true_arm = Arm(payload=1.0, friction=0.5)
    exact = true_arm
    wrong = Arm()  # payload와 마찰을 모르는 모델

    print("== 1. 추종 실험 (true: payload 1.0kg, friction 0.5) RMS 오차 [deg], t>=1s ==")
    results = {}
    for label, model, ctrl in [
        ("PID(모델 없음)", wrong, "pid"),
        ("PD+중력보상(틀린 모델)", wrong, "pd_g"),
        ("계산 토크(정확한 모델)", exact, "ctc"),
        ("계산 토크(틀린 모델)", wrong, "ctc"),
        ("계산 토크+적분(틀린 모델)", wrong, "ctc_i"),
    ]:
        ts, errs, taus = run_tracking(true_arm, model, ctrl)
        r = rms_deg(errs, ts)
        sat = np.mean(np.any(np.abs(taus) >= TAU_MAX - 1e-9, axis=1)) * 100
        print(f"{label:24s} q1 {r[0]:7.3f}  q2 {r[1]:7.3f}  max|e| {np.degrees(np.abs(errs[ts>=1]).max()):7.3f}  포화비율 {sat:5.1f}%")
        results[label] = (ts, errs, taus)

    fig, axes = plt.subplots(2, 1, figsize=(8, 5.6), sharex=True)
    for label, (ts, errs, _) in results.items():
        for j in range(2):
            axes[j].plot(ts, np.degrees(errs[:, j]), label=label, lw=1.3)
    for j in range(2):
        axes[j].set_ylabel(f"관절 {j+1} 오차 [deg]")
        axes[j].grid(alpha=0.3)
        axes[j].axhline(0, color="k", lw=0.6)
    axes[1].set_xlabel("시간 [s]")
    axes[0].legend(fontsize=8, ncol=2)
    axes[0].set_title("2링크 팔 추종 오차 — 실제 팔에는 모르는 1 kg 하중과 마찰")
    fig.tight_layout()
    fig.savefig("tracking-error.png", dpi=150)
    plt.close(fig)

    print("\n== 2. 적분 와인드업 (토크 한계 2 N m, 목표 1 rad) ==")
    fig, ax = plt.subplots(figsize=(8, 3.6))
    for aw, label in [(False, "PID (와인드업)"), (True, "PID + 조건부 적분")]:
        out = run_windup(aw)
        t, th = out[:, 0], out[:, 1]
        over = (th.max() - 1.0) * 100
        idx = np.where(np.abs(th - 1.0) > 0.02)[0]
        settle = t[idx[-1]] if len(idx) else 0.0
        print(f"{label:18s} 오버슈트 {over:6.1f}%  2% 정착 시간 {settle:5.2f}s  적분 최대 {out[:,2].max():.3f}")
        ax.plot(t, th, label=label)
    ax.axhline(1.0, color="k", lw=0.6, ls="--")
    ax.set_xlabel("시간 [s]"); ax.set_ylabel("관절 각도 [rad]")
    ax.set_title("토크 포화 아래의 적분 와인드업")
    ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig("windup.png", dpi=150); plt.close(fig)

    print("\n== 3. PD+중력보상 리아푸노프 함수 ==")
    t, V, qf, qd = run_lyapunov()
    dV = np.diff(V)
    print(f"V(0)={V[0]:.4f}  V(T)={V[-1]:.2e}  최대 증가량 {dV.max():.2e}  최종 오차 {np.abs(qf-qd).max():.2e} rad")

    print("\n== 4. 작업공간 관성 Lambda(q) = (J M^-1 J^T)^-1 ==")
    arm = Arm()
    for q2 in [np.pi / 2, np.pi / 6, 0.05]:
        q = np.array([0.0, q2])
        J = arm.J(q)
        Lam = np.linalg.inv(J @ np.linalg.solve(arm.M(q), J.T))
        ev = np.linalg.eigvalsh(Lam)
        print(f"q2={np.degrees(q2):5.1f}deg  고유값 {ev[0]:8.3f} {ev[1]:10.3f} kg  조건수 {ev[1]/ev[0]:9.1f}")

    print("\n== 5. 벽 접촉 임피던스 제어 (벽 x=0.55, 벽 강성 20000 N/m, 목표는 벽 5cm 안) ==")
    fig, axes = plt.subplots(2, 1, figsize=(8, 5.6), sharex=True)
    for kst in [200.0, 1000.0, 5000.0]:
        out = run_impedance(kst)
        t, x, f = out[:, 0], out[:, 1], out[:, 2]
        fss = f[t > 2.5].mean()
        print(f"K={kst:6.0f} N/m  최대 접촉력 {f.max():7.2f} N  정상 접촉력 {fss:7.2f} N  "
              f"이론값 K*0.05*Kw/(K+Kw)={kst*0.05*K_WALL/(kst+K_WALL):6.2f} N  최대 침투 {1000*(x.max()-WALL_X):5.2f} mm  "
              f"토크 포화 비율(t>2s) {100*out[t>2,3].mean():5.1f}%")
        axes[0].plot(t, 100 * (x - WALL_X), label=f"K = {kst:.0f} N/m")
        axes[1].plot(t, f, label=f"K = {kst:.0f} N/m")
    xd_curve = [run_xd(tt) for tt in out[:, 0]]
    axes[0].plot(out[:, 0], 100 * (np.array(xd_curve) - WALL_X), "k--", lw=0.8, label="목표 x_d")
    axes[0].axhline(0, color="gray", lw=0.8)
    axes[0].set_ylabel("벽까지 거리 x - x_wall [cm]")
    axes[1].set_ylabel("접촉력 [N]"); axes[1].set_xlabel("시간 [s]")
    axes[0].set_title("임피던스 제어로 벽 밀기 — 강성 K가 접촉력을 정한다")
    for a in axes:
        a.grid(alpha=0.3); a.legend(fontsize=8)
    fig.tight_layout(); fig.savefig("impedance-wall.png", dpi=150); plt.close(fig)

    print("\n== 6. Slotine-Li 적응 제어 (명목 모델 payload 0, friction 0에서 출발) ==")
    fig, axes = plt.subplots(2, 1, figsize=(8, 5.6), sharex=True)
    ts_c, errs_c, _ = results["계산 토크(틀린 모델)"]
    axes[0].plot(ts_c, np.degrees(errs_c[:, 1]), lw=1.2, label="계산 토크(틀린 모델)")
    for adapt, label in [(False, "Slotine-Li, 적응 끔"), (True, "Slotine-Li, 적응 켬")]:
        ts, errs, pis, taus = run_adaptive(true_arm, adapt)
        r = rms_deg(errs, ts)
        r_late = rms_deg(errs, ts, t0=4.0)
        sat = np.mean(np.any(np.abs(taus) >= TAU_MAX - 1e-9, axis=1)) * 100
        print(f"{label:20s} RMS(t>=1s) q1 {r[0]:6.3f} q2 {r[1]:6.3f}  RMS(t>=4s) q1 {r_late[0]:6.3f} q2 {r_late[1]:6.3f}  "
              f"추정 payload {pis[-1,0]:5.3f} kg  추정 마찰 {pis[-1,1]:5.3f}  포화비율 {sat:4.1f}%")
        axes[0].plot(ts, np.degrees(errs[:, 1]), lw=1.2, label=label)
        if adapt:
            axes[1].plot(ts, pis[:, 0], label="추정 하중 [kg] (참값 1.0)")
            axes[1].plot(ts, pis[:, 1], label="추정 마찰 [N m s/rad] (참값 0.5)")
    axes[1].axhline(1.0, color="k", lw=0.6, ls="--"); axes[1].axhline(0.5, color="gray", lw=0.6, ls="--")
    axes[0].set_ylabel("관절 2 오차 [deg]"); axes[1].set_ylabel("파라미터 추정값")
    axes[1].set_xlabel("시간 [s]")
    axes[0].set_title("Slotine-Li 적응 제어 — 하중과 마찰을 추정하며 추종 오차를 줄인다")
    for a in axes:
        a.grid(alpha=0.3); a.legend(fontsize=8)
    fig.tight_layout(); fig.savefig("adaptive-control.png", dpi=150); plt.close(fig)


if __name__ == "__main__":
    main()
