# 材料曲线读数与拟合（细则-对标SW-23 补记）

材料库里由官方曲线读数、拟合得到的参数，原始读数和脚本放这里，可复算。

- `pc_makrolon2405_粘度曲线_pdf坐标.json`：科思创 Makrolon 2405 粘度曲线矢量 PDF 里 290/300/310 °C 三条折线的页面坐标（单位 pt）。坐标轴：x 10¹ 在 101.03、10² 在 271.51；y 10³ 在 125.01、10² 在 315.50（每十倍 190.485）。
- `读图_pc_比热导热.py`：从 Turk & Svenšek（Polymers 2023, 15, 2841）图 A2 按像素读比热、导热折线转折点。
- `pom_hostaform_c9021_粘度与pvT.json`：Hostaform C 9021 CAMPUS 数据表（2024-12-20）矢量图换算后的数据点：粘度 (剪切速率 1/s, Pa·s)，pvT (°C, cm³/g)，按压力分组（MPa）。
- `拟合_tait.py`：两域 Tait 13 个系数最小二乘拟合（POM 相对误差均方根 5e-7）。
- `pom_hostaform_c9021_焓曲线_图39读数.json`：Hostaform 产品手册图 39 焓曲线按像素读数 (°C, kJ/kg)；比热表由它按单调分段线性比热拟合。
- `pa6_ultramid_b3s_粘度与pvT.json`：Ultramid B3S CAMPUS 数据表（Albis 公开 PDF）矢量图换算后的点：粘度 250/260/270 °C，pvT 0.1–200 MPa。
- `pa6_ultramid_b3s_DSC冷却_图7C读数.json`：Nanomaterials 2021, 11, 2127 图 7C（B3S 熔体 10 K/min 冷却）热流读数 (°C, W/g)；放热峰对直线基线积分 × 6 = 结晶潜热 J/g。
- PA6 导热取 Knoll & Heim（Polymers 2024, 16, 1265）图 23 各温度四个压力读数的平均：50 °C 0.234、100 °C 0.254、150 °C 0.262、200 °C 0.271、250 °C 0.246、270 °C 0.241 W/(m·K)。
