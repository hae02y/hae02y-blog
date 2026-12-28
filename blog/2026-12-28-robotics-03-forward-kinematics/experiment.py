"""처음 만나는 로보틱스 3장 실험: 순기구학을 DH와 PoE로 구현하고 비교한다.

실행: python experiment.py  (numpy, scipy, matplotlib 필요)
출력: JSON 요약(stdout)과 같은 폴더의 PNG 차트 3개

1. UR5e 공칭 DH 파라미터(Universal Robots 공식 문서)로
   표준 DH, 수정 DH, PoE(공간형), PoE(몸체형), URDF 형식 순기구학을 각각 계산하고 오차를 비교한다.
2. 기준 좌표계를 바꿔도 PoE 공식이 그대로 성립하는지(좌표계 독립성) 수치로 확인한다.
3. 평행한 두 관절축 중 하나를 eps만큼 기울였을 때 DH 파라미터와 나사축 파라미터가 얼마나 변하는지 잰다.
4. 평면 3R 팔의 도달 작업공간과 손재주(dexterous) 작업공간을 격자로 계산한다.
5. UR5e 관절 각도를 무작위로 뽑아 손끝 위치 점구름을 그린다.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
import matplotlib.ticker
import numpy as np
from scipy.linalg import expm

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

OUT = Path(__file__).resolve().parent
RNG = np.random.default_rng(3)

# ---------------------------------------------------------------------------
# 기본 연산: 2장에서 만든 SE(3) 도구
# ---------------------------------------------------------------------------

def rot_x(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_z(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def rot_y(a: float) -> np.ndarray:
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def homog(r: np.ndarray, p) -> np.ndarray:
    t = np.eye(4)
    t[:3, :3] = r
    t[:3, 3] = p
    return t


def trans(x=0.0, y=0.0, z=0.0) -> np.ndarray:
    return homog(np.eye(3), [x, y, z])


def skew(w: np.ndarray) -> np.ndarray:
    return np.array([[0, -w[2], w[1]], [w[2], 0, -w[0]], [-w[1], w[0], 0]])


def inv_T(t: np.ndarray) -> np.ndarray:
    r, p = t[:3, :3], t[:3, 3]
    return homog(r.T, -r.T @ p)


def adjoint(t: np.ndarray) -> np.ndarray:
    """twist를 (w, v) 순서로 쓸 때의 6x6 수반 행렬."""
    r, p = t[:3, :3], t[:3, 3]
    ad = np.zeros((6, 6))
    ad[:3, :3] = r
    ad[3:, 3:] = r
    ad[3:, :3] = skew(p) @ r
    return ad


def twist_hat(s: np.ndarray) -> np.ndarray:
    m = np.zeros((4, 4))
    m[:3, :3] = skew(s[:3])
    m[:3, 3] = s[3:]
    return m


def exp_twist(s: np.ndarray, theta: float) -> np.ndarray:
    """단위 나사축 S=(w, v)의 닫힌 형태 지수 사상 (Modern Robotics 식 3.88과 같은 형태)."""
    w, v = s[:3], s[3:]
    if np.linalg.norm(w) < 1e-12:  # 직동 관절: 순수 병진
        return homog(np.eye(3), v * theta)
    W = skew(w)
    R = np.eye(3) + np.sin(theta) * W + (1 - np.cos(theta)) * W @ W
    G = np.eye(3) * theta + (1 - np.cos(theta)) * W + (theta - np.sin(theta)) * W @ W
    return homog(R, G @ v)


# ---------------------------------------------------------------------------
# DH 두 가지 규약
# ---------------------------------------------------------------------------

def dh_standard(theta, d, a, alpha) -> np.ndarray:
    """표준(원래) DH: T_{i-1,i} = Rz(theta) Tz(d) Tx(a) Rx(alpha)."""
    return homog(rot_z(theta), [0, 0, 0]) @ trans(z=d) @ trans(x=a) @ homog(rot_x(alpha), [0, 0, 0])


def dh_modified(alpha_prev, a_prev, theta, d) -> np.ndarray:
    """수정(Craig) DH: T_{i-1,i} = Rx(alpha_{i-1}) Tx(a_{i-1}) Rz(theta) Tz(d)."""
    return homog(rot_x(alpha_prev), [0, 0, 0]) @ trans(x=a_prev) @ homog(rot_z(theta), [0, 0, 0]) @ trans(z=d)


# UR5e 공칭 값. 출처: Universal Robots, "DH Parameters for calculations of kinematics and dynamics"
# https://www.universal-robots.com/articles/ur/application-installation/dh-parameters-for-calculations-of-kinematics-and-dynamics/
UR5E = {
    "a": np.array([0.0, -0.425, -0.3922, 0.0, 0.0, 0.0]),
    "d": np.array([0.1625, 0.0, 0.0, 0.1333, 0.0997, 0.0996]),
    "alpha": np.array([np.pi / 2, 0.0, 0.0, np.pi / 2, -np.pi / 2, 0.0]),
}


def fk_dh_standard(q: np.ndarray, p=UR5E) -> np.ndarray:
    t = np.eye(4)
    for i in range(6):
        t = t @ dh_standard(q[i], p["d"][i], p["a"][i], p["alpha"][i])
    return t


def standard_to_modified(p=UR5E):
    """표준 DH 표를 수정 DH 표로 옮긴다. 숫자는 같고 붙는 행이 한 칸 밀린다."""
    n = len(p["a"])
    alpha_prev = np.concatenate([[0.0], p["alpha"][:-1]])
    a_prev = np.concatenate([[0.0], p["a"][:-1]])
    # 마지막 링크의 a6, alpha6는 수정 DH 표에 자리가 없으므로 공구 변환으로 뺀다.
    tool = trans(x=p["a"][n - 1]) @ homog(rot_x(p["alpha"][n - 1]), [0, 0, 0])
    return {"alpha_prev": alpha_prev, "a_prev": a_prev, "d": p["d"].copy(), "tool": tool}


def fk_dh_modified(q: np.ndarray, m) -> np.ndarray:
    t = np.eye(4)
    for i in range(6):
        t = t @ dh_modified(m["alpha_prev"][i], m["a_prev"][i], q[i], m["d"][i])
    return t @ m["tool"]


# ---------------------------------------------------------------------------
# PoE: 영 자세의 기하만으로 나사축을 뽑는다
# ---------------------------------------------------------------------------

def screw_axes_from_zero_pose(p=UR5E):
    """q=0 자세에서 관절 i의 축 방향(z_{i-1})과 축 위 한 점(o_{i-1})을 읽어 공간 나사축을 만든다."""
    t = np.eye(4)
    S = []
    for i in range(6):
        w = t[:3, 2]
        point = t[:3, 3]
        S.append(np.concatenate([w, -np.cross(w, point)]))
        t = t @ dh_standard(0.0, p["d"][i], p["a"][i], p["alpha"][i])
    return np.array(S).T, t  # (6, n), M


def fk_poe_space(q, S, M) -> np.ndarray:
    t = np.eye(4)
    for i in range(S.shape[1]):
        t = t @ exp_twist(S[:, i], q[i])
    return t @ M


def fk_poe_body(q, B, M) -> np.ndarray:
    t = M.copy()
    for i in range(B.shape[1]):
        t = t @ exp_twist(B[:, i], q[i])
    return t


def pose_err(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    dp = np.linalg.norm(a[:3, 3] - b[:3, 3])
    dr = np.linalg.norm(a[:3, :3] - b[:3, :3])
    return float(dp), float(dr)


# ---------------------------------------------------------------------------
# URDF: 실제 소프트웨어가 기구학을 저장하는 방식
# ---------------------------------------------------------------------------

def rpy_from_R(r: np.ndarray) -> tuple[float, float, float]:
    """URDF rpy (고정축 X-Y-Z, R = Rz(yaw) Ry(pitch) Rx(roll))."""
    pitch = np.arcsin(-np.clip(r[2, 0], -1, 1))
    roll = np.arctan2(r[2, 1], r[2, 2])
    yaw = np.arctan2(r[1, 0], r[0, 0])
    return float(roll), float(pitch), float(yaw)


def ur5e_urdf(p=UR5E, fmt: str = ".6g") -> str:
    """표준 DH를 URDF joint origin으로 묶어 쓴다: origin_i = Tz(d_{i-1}) Tx(a_{i-1}) Rx(alpha_{i-1})."""
    lines = ['<robot name="ur5e_from_dh">', '  <link name="base"/>']
    parent = "base"
    for i in range(6):
        if i == 0:
            o = np.eye(4)
        else:
            o = trans(z=p["d"][i - 1]) @ trans(x=p["a"][i - 1]) @ homog(rot_x(p["alpha"][i - 1]), [0, 0, 0])
        r, pi_, y = rpy_from_R(o[:3, :3])
        xyz = o[:3, 3]
        child = f"link{i + 1}"
        lines += [
            f'  <link name="{child}"/>',
            f'  <joint name="joint{i + 1}" type="revolute">',
            f'    <parent link="{parent}"/><child link="{child}"/>',
            f'    <origin xyz="{xyz[0]:{fmt}} {xyz[1]:{fmt}} {xyz[2]:{fmt}}" rpy="{r:{fmt}} {pi_:{fmt}} {y:{fmt}}"/>',
            '    <axis xyz="0 0 1"/>',
            '    <limit lower="-6.2832" upper="6.2832" effort="150" velocity="3.14"/>',
            '  </joint>',
        ]
        parent = child
    o = trans(z=p["d"][5]) @ trans(x=p["a"][5]) @ homog(rot_x(p["alpha"][5]), [0, 0, 0])
    r, pi_, y = rpy_from_R(o[:3, :3])
    xyz = o[:3, 3]
    lines += [
        '  <link name="tool0"/>',
        '  <joint name="flange" type="fixed">',
        f'    <parent link="{parent}"/><child link="tool0"/>',
        f'    <origin xyz="{xyz[0]:{fmt}} {xyz[1]:{fmt}} {xyz[2]:{fmt}}" rpy="{r:{fmt}} {pi_:{fmt}} {y:{fmt}}"/>',
        '  </joint>',
        '</robot>',
    ]
    return "\n".join(lines)


def fk_urdf(urdf: str, q: np.ndarray, tip: str = "tool0") -> np.ndarray:
    """아주 작은 URDF 순기구학: 각 joint마다 T = T * origin * Rot(axis, q)."""
    root = ET.fromstring(urdf)
    joints = {}
    for j in root.findall("joint"):
        child = j.find("child").get("link")
        joints[child] = j
    chain = []
    link = tip
    while link in joints:
        chain.append(joints[link])
        link = joints[link].find("parent").get("link")
    chain.reverse()
    t = np.eye(4)
    k = 0
    for j in chain:
        o = j.find("origin")
        xyz = np.array([float(v) for v in o.get("xyz").split()])
        r, pch, y = (float(v) for v in o.get("rpy").split())
        t = t @ homog(rot_z(y) @ rot_y(pch) @ rot_x(r), xyz)
        if j.get("type") in ("revolute", "continuous"):
            axis = np.array([float(v) for v in j.find("axis").get("xyz").split()])
            t = t @ exp_twist(np.concatenate([axis, np.zeros(3)]), q[k])
            k += 1
        elif j.get("type") == "prismatic":
            axis = np.array([float(v) for v in j.find("axis").get("xyz").split()])
            t = t @ trans(*(axis * q[k]))
            k += 1
    return t


# ---------------------------------------------------------------------------
# 평행축에서 DH가 흔들리는 문제
# ---------------------------------------------------------------------------

def dh_between_lines(p1, z1, x1, p2, z2):
    """축 1(점 p1, 방향 z1, 기존 x축 x1)에서 축 2까지의 표준 DH (d, a, alpha)를 공통 수선으로 구한다.

    평행하면 공통 수선이 무수히 많으므로 p2를 지나는 것을 고른다(관례).
    """
    z1 = z1 / np.linalg.norm(z1)
    z2 = z2 / np.linalg.norm(z2)
    n = np.cross(z1, z2)
    if np.linalg.norm(n) < 1e-12:
        d = float(np.dot(p2 - p1, z1))
        foot1 = p1 + d * z1
        x = p2 - foot1
        a = float(np.linalg.norm(x))
        x = x / a
        alpha = 0.0
        return d, a, alpha
    n2 = float(np.dot(n, n))           # = 1 - (z1.z2)^2, 뺄셈 없이 계산해 상쇄 오차를 피한다
    n_hat = n / np.sqrt(n2)
    w0 = p2 - p1
    s = float(np.dot(np.cross(w0, z2), n)) / n2   # 축 1 위 최근접점의 매개변수
    c1 = p1 + s * z1
    a = float(np.dot(w0, n_hat))       # 공통 수선의 (부호 있는) 길이
    x = n_hat
    d = s
    alpha = float(np.arctan2(np.dot(np.cross(z1, z2), x), np.dot(z1, z2)))
    _ = c1
    return d, a, alpha


def parallel_axis_sweep(L=0.425):
    """축 1: 원점을 지나는 z축. 축 2: (L,0,0)을 지나고 y축으로 eps만큼 기울인 축."""
    eps_list = np.logspace(-6, -1, 26)
    rows = []
    s_nom = np.concatenate([[0, 0, 1], -np.cross([0, 0, 1], [L, 0, 0])])
    d0, a0, al0 = dh_between_lines(np.zeros(3), np.array([0, 0, 1.0]), np.array([1.0, 0, 0]),
                                   np.array([L, 0, 0]), np.array([0, 0, 1.0]))
    for eps in eps_list:
        z2 = np.array([np.sin(eps), 0, np.cos(eps)])
        d, a, al = dh_between_lines(np.zeros(3), np.array([0, 0, 1.0]), np.array([1.0, 0, 0]),
                                    np.array([L, 0, 0]), z2)
        s = np.concatenate([z2, -np.cross(z2, [L, 0, 0])])
        rows.append({
            "eps": float(eps),
            "dh_d": d, "dh_a": a, "dh_alpha": al,
            "dh_jump": float(np.sqrt((d - d0) ** 2 + (a - a0) ** 2)),
            "poe_jump": float(np.linalg.norm(s - s_nom)),
        })
    return {"nominal": {"d": d0, "a": a0, "alpha": al0}, "rows": rows}


# ---------------------------------------------------------------------------
# 작업공간
# ---------------------------------------------------------------------------

def planar_3r_workspace(L=(1.0, 0.7, 0.2), n_grid=241, n_phi=72):
    """격자점마다 '도달 가능'과 '모든 손끝 방향으로 도달 가능'을 판정한다.

    손끝 p, 방향 phi에서 손목점 w = p - L3 (cos phi, sin phi) 이 |L1-L2| <= |w| <= L1+L2 이면 해가 있다.
    """
    L1, L2, L3 = L
    r_in, r_out = abs(L1 - L2), L1 + L2
    lim = L1 + L2 + L3 + 0.05
    xs = np.linspace(-lim, lim, n_grid)
    X, Y = np.meshgrid(xs, xs)
    P = np.stack([X.ravel(), Y.ravel()], axis=1)
    phis = np.linspace(0, 2 * np.pi, n_phi, endpoint=False)
    ok = np.zeros((P.shape[0], n_phi), dtype=bool)
    for k, ph in enumerate(phis):
        w = P - L3 * np.array([np.cos(ph), np.sin(ph)])
        r = np.linalg.norm(w, axis=1)
        ok[:, k] = (r >= r_in) & (r <= r_out)
    reach = ok.any(axis=1).reshape(X.shape)
    dext = ok.all(axis=1).reshape(X.shape)
    cell = (xs[1] - xs[0]) ** 2
    return {
        "X": X, "Y": Y, "reach": reach, "dext": dext,
        "reach_area": float(reach.sum() * cell),
        "dext_area": float(dext.sum() * cell),
        "reach_area_exact": float(np.pi * ((r_out + L3) ** 2 - max(r_in - L3, 0) ** 2)),
        "dext_area_exact": float(np.pi * ((r_out - L3) ** 2 - (r_in + L3) ** 2)),
    }


def planar_2r_fk(q1, q2, L1=1.0, L2=0.7):
    x = L1 * np.cos(q1) + L2 * np.cos(q1 + q2)
    y = L1 * np.sin(q1) + L2 * np.sin(q1 + q2)
    return x, y


def main() -> None:
    res: dict = {}

    # 1) UR5e: 다섯 가지 구현 비교
    mdh = standard_to_modified()
    S, M = screw_axes_from_zero_pose()
    B = adjoint(inv_T(M)) @ S
    urdf = ur5e_urdf()                 # 사람이 흔히 쓰는 6자리 표기 (pi/2 -> 1.5708)
    urdf_full = ur5e_urdf(fmt=".17g")  # 배정밀도를 그대로 쓴 표기

    Q = RNG.uniform(-np.pi, np.pi, size=(2000, 6))
    errs = {"modified_dh": [], "poe_space": [], "poe_body": [], "urdf_6digits": [], "urdf_full": [], "expm_vs_closed": []}
    for q in Q:
        ref = fk_dh_standard(q)
        for key, t in (("modified_dh", fk_dh_modified(q, mdh)),
                       ("poe_space", fk_poe_space(q, S, M)),
                       ("poe_body", fk_poe_body(q, B, M)),
                       ("urdf_6digits", fk_urdf(urdf, q)),
                       ("urdf_full", fk_urdf(urdf_full, q))):
            errs[key].append(max(pose_err(ref, t)))
        i = RNG.integers(6)
        errs["expm_vs_closed"].append(float(np.abs(expm(twist_hat(S[:, i]) * q[i]) - exp_twist(S[:, i], q[i])).max()))
    res["ur5e"] = {
        "M": np.round(M, 4).tolist(),
        "S_space": np.round(S.T, 4).tolist(),
        "B_body": np.round(B.T, 4).tolist(),
        "max_err_vs_standard_dh": {k: float(np.max(v)) for k, v in errs.items()},
        "modified_dh_table": {
            "alpha_prev": np.round(mdh["alpha_prev"], 4).tolist(),
            "a_prev": mdh["a_prev"].tolist(),
            "d": mdh["d"].tolist(),
        },
    }
    q_demo = np.array([0.0, -np.pi / 2, np.pi / 2, -np.pi / 2, -np.pi / 2, 0.0])
    res["ur5e"]["urdf_joint2_origin"] = [ln.strip() for ln in urdf.splitlines() if "origin" in ln][1]
    res["ur5e"]["demo_q"] = np.round(q_demo, 4).tolist()
    res["ur5e"]["demo_pose"] = np.round(fk_dh_standard(q_demo), 4).tolist()

    # 2) 좌표계 독립성: 기준계를 C로 바꾸면 S' = Ad_C S, M' = C M
    C = homog(rot_z(0.7) @ rot_x(-0.3), [0.5, -0.2, 0.8])
    S_c = adjoint(C) @ S
    M_c = C @ M
    worst = 0.0
    for q in Q[:500]:
        lhs = C @ fk_poe_space(q, S, M)
        rhs = fk_poe_space(q, S_c, M_c)
        worst = max(worst, max(pose_err(lhs, rhs)))
    # 축 위의 다른 점을 골라도 나사축은 같다
    q_point_shift = []
    for i in range(6):
        w, v = S[:3, i], S[3:, i]
        p0 = np.cross(w, v)  # |w|=1이면 w x v는 원점에서 축에 내린 수선의 발
        p1 = p0 + 0.37 * w
        q_point_shift.append(float(np.linalg.norm(-np.cross(w, p1) - v)))
    res["frame_independence"] = {"max_err": worst, "point_on_axis_shift_err": max(q_point_shift)}

    # 3) 평행축 민감도
    sweep = parallel_axis_sweep()
    res["parallel_axis"] = {
        "nominal": sweep["nominal"],
        "samples": [r for r in sweep["rows"] if any(np.isclose(r["eps"], e, rtol=0.05) for e in (1e-6, 1e-4, 1e-2, 1e-1))],
    }

    # 4) 평면 3R 작업공간
    ws = planar_3r_workspace()
    res["planar_3r"] = {k: round(v, 4) for k, v in ws.items() if k.endswith(("area", "exact"))}

    # 5) UR5e 손끝 점구름
    Qc = RNG.uniform(-np.pi, np.pi, size=(20000, 6))
    pts = np.array([fk_dh_standard(q)[:3, 3] for q in Qc])
    r = np.linalg.norm(pts, axis=1)
    shoulder = np.array([0, 0, UR5E["d"][0]])
    rs = np.linalg.norm(pts - shoulder, axis=1)
    res["ur5e_cloud"] = {
        "n": int(len(pts)),
        "max_dist_from_base": round(float(r.max()), 4),
        "max_dist_from_shoulder": round(float(rs.max()), 4),
        "min_dist_from_shoulder": round(float(rs.min()), 4),
        "z_range": [round(float(pts[:, 2].min()), 4), round(float(pts[:, 2].max()), 4)],
    }

    # ---- 차트 1: 2R/3R 작업공간
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.8))
    q1 = RNG.uniform(-np.pi, np.pi, 4000)
    q2 = RNG.uniform(-np.pi, np.pi, 4000)
    x, y = planar_2r_fk(q1, q2)
    axes[0].scatter(x, y, s=2, c="#3b6fb6", alpha=0.5, label="관절 범위 ±180°")
    q2l = RNG.uniform(-np.pi / 2, np.pi / 2, 4000)
    q1l = RNG.uniform(-np.pi / 3, np.pi / 3, 4000)
    xl, yl = planar_2r_fk(q1l, q2l)
    axes[0].scatter(xl, yl, s=2, c="#d9822b", alpha=0.6, label="q1 ±60°, q2 ±90°")
    axes[0].set_title("2링크 평면 팔 (L1=1.0, L2=0.7)")
    axes[0].set_aspect("equal")
    axes[0].legend(loc="lower left", fontsize=8, markerscale=4)
    axes[0].set_xlabel("x"); axes[0].set_ylabel("y")
    axes[1].contourf(ws["X"], ws["Y"], ws["reach"].astype(float), levels=[0.5, 1.5], colors=["#c9d7ee"])
    axes[1].contourf(ws["X"], ws["Y"], ws["dext"].astype(float), levels=[0.5, 1.5], colors=["#3b6fb6"])
    axes[1].set_title("3링크 평면 팔: 도달(옅은색) vs 손재주(진한색)")
    axes[1].set_aspect("equal")
    axes[1].set_xlabel("x"); axes[1].set_ylabel("y")
    fig.tight_layout()
    fig.savefig(OUT / "planar-workspace.png", dpi=150)
    plt.close(fig)

    # ---- 차트 2: 평행축 민감도
    rows = sweep["rows"]
    e = np.array([r["eps"] for r in rows])
    fig, ax = plt.subplots(figsize=(7, 4.4))
    ax.loglog(e, [abs(r["dh_d"]) for r in rows], "o-", c="#c0392b", ms=3, label="DH의 |d| (m)")
    ax.loglog(e, [r["dh_jump"] for r in rows], "--", c="#c0392b", alpha=0.6, label="DH (d, a) 변화량")
    ax.loglog(e, [r["poe_jump"] for r in rows], "s-", c="#3b6fb6", ms=3, label="나사축 S 변화량")
    ax.set_xlabel("두 번째 축의 기울기 ε (rad)")
    ax.set_ylabel("파라미터 크기·변화량")
    ax.set_title("평행축을 ε만큼 기울였을 때")
    sci = matplotlib.ticker.FuncFormatter(lambda v, _: f"1e{int(round(np.log10(v)))}" if v > 0 else "")
    ax.xaxis.set_major_formatter(sci)
    ax.yaxis.set_major_formatter(sci)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "dh-parallel-axis.png", dpi=150)
    plt.close(fig)

    # ---- 차트 3: UR5e 점구름
    fig = plt.figure(figsize=(10, 4.8))
    ax3 = fig.add_subplot(1, 2, 1, projection="3d")
    sub = pts[:6000]
    ax3.scatter(sub[:, 0], sub[:, 1], sub[:, 2], s=0.6, c=sub[:, 2], cmap="viridis", alpha=0.6)
    ax3.set_title("UR5e 공칭 DH: 무작위 관절각 손끝 위치")
    ax3.set_xlabel("x (m)"); ax3.set_ylabel("y (m)"); ax3.set_zlabel("z (m)")
    ax3.set_box_aspect((1, 1, 1))
    ax2 = fig.add_subplot(1, 2, 2)
    mask = np.abs(pts[:, 1]) < 0.03
    ax2.scatter(pts[mask, 0], pts[mask, 2], s=2, c="#3b6fb6", alpha=0.6)
    ax2.set_aspect("equal")
    ax2.set_title("|y| < 3 cm 단면 (x–z)")
    ax2.set_xlabel("x (m)"); ax2.set_ylabel("z (m)")
    fig.tight_layout()
    fig.savefig(OUT / "ur5e-reachable-cloud.png", dpi=150)
    plt.close(fig)

    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
