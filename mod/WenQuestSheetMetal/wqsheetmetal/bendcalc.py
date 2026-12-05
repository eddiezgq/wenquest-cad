# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 WenQuest
"""折弯计算（细则-对标SW-5 第三节）：折弯余量、折弯扣除和 K 因子互换。纯函数，角度用弧度。

K 因子按 ANSI 定义：中性层离内表面的距离 / 板厚（钣金插件 KFactorStandard = "ansi"）。
- 折弯余量 BA = θ·(R + K·T)
- 外侧退让 OSSB = (R + T)·tan(θ/2)；折弯扣除 BD = 2·OSSB − BA
"""

import math

RIGHT = math.pi / 2


def allowance(theta, R, T, K):
    """折弯余量 BA。"""
    return theta * (R + K * T)


def deduction(theta, R, T, K):
    """折弯扣除 BD。"""
    return 2 * (R + T) * math.tan(theta / 2) - allowance(theta, R, T, K)


def k_from_allowance(BA, R, T, theta=RIGHT):
    """由折弯余量求 K。"""
    return (BA / theta - R) / T


def k_from_deduction(BD, R, T, theta=RIGHT):
    """由折弯扣除求 K：K = [2(R + T)tan(θ/2) − BD − θR] / (θT)。"""
    return (2 * (R + T) * math.tan(theta / 2) - BD - theta * R) / (theta * T)


RULES = ("K", "BD", "BA")  # 三种填法：K 因子、折弯扣除、折弯余量（后两种按 90° 折弯给）


def k_factor(rule, value, R, T):
    """按填法把填的值换成 K 因子；超出 0–1 的报错（板厚、半径和值对不上）。"""
    if rule == "K":
        k = float(value)
    elif rule == "BD":
        k = k_from_deduction(value, R, T)
    elif rule == "BA":
        k = k_from_allowance(value, R, T)
    else:
        raise ValueError(rule)
    if not 0.0 <= k <= 1.0:
        raise ValueError("K = {:.4f}，不在 0–1 之间：检查板厚、内半径和{}".format(
            k, {"K": "K 因子", "BD": "折弯扣除", "BA": "折弯余量"}[rule]))
    return k
