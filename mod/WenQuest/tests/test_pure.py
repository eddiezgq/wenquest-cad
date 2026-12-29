"""不要 FreeCAD 的测试：缺省怎么写、命令区布局。"""

from wenquest import PARAM_PATH, WORKBENCH, defaults, layout


class FakeGroup(dict):
    def _get(self, k, d):
        return self.get(k, d)

    def GetString(self, k, d=""):
        return self._get(k, d)

    def GetInt(self, k, d=0):
        return self._get(k, d)

    def GetBool(self, k, d=False):
        return self._get(k, d)

    def SetString(self, k, v):
        self[k] = v

    def SetInt(self, k, v):
        self[k] = v

    def SetBool(self, k, v):
        self[k] = v

    def GetUnsigned(self, k, d=0):
        return self._get(k, d)

    def SetUnsigned(self, k, v):
        self[k] = v

    def GetBools(self):
        return [k for k, v in self.items() if isinstance(v, bool)]


class FakeParams(dict):
    def __call__(self, path):
        return self.setdefault(path, FakeGroup())


def test_first_run_writes_solidworks_defaults():
    p = FakeParams()
    keys = {}
    done = defaults.apply(p, lambda c, k: keys.setdefault(c, k) is not None)
    assert p(defaults.GENERAL)["AutoloadModule"] == WORKBENCH
    assert p(defaults.VIEW)["NavigationStyle"] == "Gui::SolidWorksNavigationStyle"
    assert p(defaults.UNITS)["UserSchema"] == 6                      # mm 显示（0.005 不变成 5 µm）
    assert p(defaults.TD_STANDARDS)["LineStandard"] == 2             # ISO 128 线型
    assert keys["Std_ViewFront"] == "Ctrl+1" and keys["Std_AlignToSelection"] == "Ctrl+8"
    assert keys["WQ_ViewOrientation"] == "Space"
    assert p(PARAM_PATH)["DefaultsVersion"] == defaults.VERSION
    assert "NavigationStyle" in done


def test_second_start_leaves_user_settings_alone():
    p = FakeParams()
    defaults.apply(p, None)
    p(defaults.VIEW)["NavigationStyle"] = "Gui::BlenderNavigationStyle"  # 用户自己改了
    assert defaults.apply(p, None) == []
    assert p(defaults.VIEW)["NavigationStyle"] == "Gui::BlenderNavigationStyle"
    # “恢复 SolidWorks 风格缺省”才改回来
    defaults.apply(p, None, force=True)
    assert p(defaults.VIEW)["NavigationStyle"] == "Gui::SolidWorksNavigationStyle"


def test_defaults_for_freecad_26():
    """26.3：新文件斜视、后台重算关、求解器按钮建老求解器；1.1.4 一项都不写；用户自己设过的不动。"""
    p = FakeParams()
    assert defaults.for_26(p, 1) == [] and not p.get(defaults.DOCUMENT)
    assert len(defaults.for_26(p, 26)) == 3
    assert p(defaults.FEM_CCX)["ResultAsPipeline"] is False
    assert p(defaults.VIEW)["NewDocumentCameraOrientation"] == "Trimetric"
    assert p(defaults.DOCUMENT)["EnableAsyncRecompute"] is False
    p(defaults.VIEW)["NewDocumentCameraOrientation"] = "Front"
    p(defaults.DOCUMENT)["EnableAsyncRecompute"] = True
    assert defaults.for_26(p, 26) == []
    assert p(defaults.VIEW)["NewDocumentCameraOrientation"] == "Front" and p(defaults.DOCUMENT)["EnableAsyncRecompute"] is True


def test_background_autoload_is_merged_not_overwritten():
    p = FakeParams()
    p(defaults.GENERAL)["BackgroundAutoloadModules"] = "BIMWorkbench"
    defaults.apply(p, None)
    mods = p(defaults.GENERAL)["BackgroundAutoloadModules"].split(",")
    assert mods[0] == "BIMWorkbench" and set(defaults.PRELOAD) <= set(mods)


def test_layout_every_document_kind_has_pages():
    assert set(layout.PAGES) == {"part", "assembly", "drawing"}
    for kind, pages in layout.PAGES.items():
        keys = [k for k, *_ in pages]
        assert len(keys) == len(set(keys)), kind
        assert "sketch" in keys and "evaluate" in keys


def test_layout_commands_are_unique_within_a_page():
    for pages in layout.PAGES.values():
        for key, _zh, _en, items in pages:
            cmds = layout.commands(items)
            assert len(cmds) == len(set(cmds)), key


def test_terms_table_every_solidworks_name_says_where_it_comes_from():
    from wenquest import terms

    t = terms.reload()
    assert len(t) > 100
    for cmd, row in t.items():
        if row["sw_zh"]:
            assert row["sw_en"], cmd
            assert row["source"], cmd  # 出处或“待核”
        else:
            assert row["wq_zh"] and row["wq_en"], cmd  # SolidWorks 没有的，问渠自己起名，中英都要


def test_terms_cover_every_partdesign_sketch_assembly_and_drawing_button():
    from wenquest import layout, terms

    t = terms.table()
    missing = [c for c in layout.all_commands()
               if c.startswith(("PartDesign_", "Sketcher_", "Assembly_", "TechDraw_")) and c not in t]
    assert missing == []


def test_label_prefers_solidworks_then_wenquest_name():
    from wenquest import terms

    assert terms.label("PartDesign_Pad", "zh") == "拉伸凸台/基体"
    assert terms.label("PartDesign_Pad", "en") == "Extruded Boss/Base"
    assert terms.label("Assembly_CreateJointSlider", "zh") == "滑动"
    assert terms.clean("测量(&M)") == "测量" and terms.clean("1 前视图") == "前视图"


# ---------------------------------------------------------------- 国标图纸（第 6 步）
# 期望值照 GB/T 14689-2008 表 1 另抄一遍（不用 gbsheets 里的常数，免得自己对自己）
GB_TABLE = {"A0": (841, 1189, 20, 10), "A1": (594, 841, 20, 10), "A2": (420, 594, 10, 10),
            "A3": (297, 420, 10, 5), "A4": (210, 297, 10, 5)}  # B, L, e, c；a = 25


def _parse(path):
    import xml.etree.ElementTree as ET

    root = ET.parse(path).getroot()
    ns = {"s": "http://www.w3.org/2000/svg"}
    return root, ns


def test_twenty_gb_sheets_are_generated_and_up_to_date():
    import os

    from wenquest import gbsheets

    names = gbsheets.all_names()
    assert len(names) == 20 == len(set(names))
    for n in names:
        p = os.path.join(gbsheets.TEMPLATE_DIR, n)
        assert os.path.exists(p), n
        size = n.split("_")[1]
        land = "_Landscape_" in n
        bind = n.endswith("_Binding.svg")
        with open(p, encoding="utf-8") as f:
            assert f.read() == gbsheets.svg(size, land, bind), n  # 改了生成程序就要重新生成


def test_gb_sheet_sizes_frames_and_title_block():
    import os

    from wenquest import gbsheets

    for n in gbsheets.all_names():
        _, size, orient, kind = n[:-4].split("_")
        b, l, e, c = GB_TABLE[size]
        w, h = (l, b) if orient == "Landscape" else (b, l)
        root, ns = _parse(os.path.join(gbsheets.TEMPLATE_DIR, n))
        assert root.get("width") == "%dmm" % w and root.get("height") == "%dmm" % h, n
        fr = root.find("s:rect[@id='frame']", ns)
        x, y, fw, fh = (float(fr.get(k)) for k in ("x", "y", "width", "height"))
        if kind == "Binding":
            assert (x, y, w - x - fw, h - y - fh) == (25, c, c, c), n
        else:
            assert (x, y, w - x - fw, h - y - fh) == (e, e, e, e), n
        tb = root.find("s:g[@id='titleblock']", ns)
        tx, ty = (float(v) for v in tb.get("transform")[len("translate("):-1].split(","))
        tf = tb.find("s:rect[@id='titleblock_frame']", ns)
        assert (float(tf.get("width")), float(tf.get("height"))) == (180, 56), n
        assert abs(tx + 180 - (x + fw)) < 1e-9 and abs(ty + 56 - (y + fh)) < 1e-9, n  # 右下角，贴着图框
        assert tx >= x - 1e-9, n  # 放得下（A4 竖放留装订边正好 180 宽）
        marks = root.find("s:g[@id='centering_marks']", ns)
        assert len(marks.findall("s:path", ns)) == 4, n


def test_gb_title_block_fields_are_editable_and_autofilled():
    import os

    from wenquest import gbsheets

    root, ns = _parse(os.path.join(gbsheets.TEMPLATE_DIR, gbsheets.DEFAULT))
    fc = "{%s}" % gbsheets.NS
    fields = {t.get(fc + "editable"): t.get(fc + "autofill") for t in root.iter("{http://www.w3.org/2000/svg}text")
              if t.get(fc + "editable")}
    for f in ["title", "drawing_number", "company", "material", "scale", "sheet_count", "sheet_number", "designer", "designer_date",
              "checker", "approver", "weight", "stage"]:
        assert f in fields, f
    assert fields["title"] == "title" and fields["scale"] == "scale" and fields["designer"] == "author"
    assert fields["designer_date"] == "date" and fields["company"] == "organization"
    assert fields["sheet_count"] == "page_count" and fields["sheet_number"] == "page_number"


# 期望值照 ISO 5457:1999 表 1 另抄一遍：幅面、绘图区、长边 × 短边的分区数
ISO_TABLE = {"A0": (1189, 841, 1159, 821, 24, 16), "A1": (841, 594, 811, 574, 16, 12), "A2": (594, 420, 564, 400, 12, 8),
             "A3": (420, 297, 390, 277, 8, 6), "A4": (210, 297, 180, 277, 4, 6)}


def test_iso_sheets_follow_iso_5457_and_carry_no_chinese():
    """英文图的图框：左 20、其余 10，分区数对，标题栏 180 宽贴右下角；ISO 7200 必填的 8 项都有；整张没有一个中文字；和生成程序一致。"""
    import os
    import re

    from wenquest import gbsheets, isosheets

    names = isosheets.all_names()
    assert len(names) == 10 == len(set(names))
    fc = "{%s}" % gbsheets.NS
    gb = {c[1] for c in gbsheets._cells() if c[1]}
    for n in names:
        p = os.path.join(isosheets.TEMPLATE_DIR, n)
        size = n.split("_")[1]
        with open(p, encoding="utf-8") as f:
            text = f.read()
        assert text == isosheets.svg(size, "Third" in n), n
        assert not re.search("[\u3000-\u9fff\uff00-\uffef]", text), n
        w, h, fw, fh, nx, ny = ISO_TABLE[size]
        root, ns = _parse(p)
        assert (root.get("width"), root.get("height")) == ("%dmm" % w, "%dmm" % h)
        fr = [float(root.find("s:rect[@id='frame']", ns).get(k)) for k in ("x", "y", "width", "height")]
        assert fr == [20, 10, fw, fh], n
        labels = [t.text for t in root.find("s:g[@id='grid']", ns).findall("s:text", ns)]
        sides = 1 if size == "A4" else 2
        assert labels.count("1") == sides and labels.count(str(nx)) == sides and str(nx + 1) not in labels, (n, labels)
        assert labels.count(isosheets.LETTERS[ny - 1]) == sides and "I" not in labels and "O" not in labels
        tb = root.find("s:g[@id='titleblock']", ns)
        tx, ty = (float(v) for v in tb.get("transform")[len("translate("):-1].split(","))
        assert (tx + 180, ty + isosheets.TB_H) == (20 + fw, 10 + fh), n
        fields = {t.get(fc + "editable") for t in root.iter("{http://www.w3.org/2000/svg}text") if t.get(fc + "editable")}
        assert {"company", "drawing_number", "approver_date", "sheet_number", "title", "approver", "designer", "document_type"} <= fields
        assert fields - gb == {"document_type", "language_code"}          # 其余字段名和国标的一样，自动填写两种通用


def test_title_block_cells_of_the_iso_sheet_fill_the_block_without_overlap():
    from wenquest import isosheets

    cells = [c[3:7] for c in isosheets.CELLS]
    assert sum(w * h for _x, _y, w, h in cells) == isosheets.TB_W * isosheets.TB_H
    for i, a in enumerate(cells):
        for b in cells[i + 1:]:
            assert a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1], (a, b)


def test_page_language_follows_the_sheet_not_the_interface():
    from types import SimpleNamespace as N

    from wenquest import gbsheets, i18n, isosheets, techreq

    def page(f):
        return N(Template=N(Template="C:\\x\\" + f))

    assert gbsheets.page_lang(page(gbsheets.DEFAULT)) == "zh" and gbsheets.page_lang(page(isosheets.DEFAULT)) == "en"
    assert gbsheets.page_lang(page("Own.svg")) is None
    try:
        for ui, name in (("zh", gbsheets.DEFAULT), ("en", isosheets.DEFAULT)):
            i18n.force(ui)
            assert gbsheets.default_name() == name and gbsheets.path().endswith(name)
            with i18n.using("en"):
                assert i18n.lang() == "en" and "ISO 2768-m" in techreq.defaults()["size_tol"] and not techreq.ticked("geo_tol", True)
            with i18n.using("zh"):
                assert "GB/T 1804-m" in techreq.defaults()["size_tol"] and techreq.ticked("geo_tol", True)
            with i18n.using(None):
                assert i18n.lang() == ui
            assert i18n.lang() == ui
    finally:
        i18n.force(None)


def test_upgrading_from_version_1_only_adds_the_new_items():
    """老用户（第 1 版缺省已写）升级：只补第 2–4 版新加的项，他自己改过的旧设置不动。"""
    p = FakeParams()
    p(PARAM_PATH)["DefaultsVersion"] = 1
    p(defaults.VIEW)["NavigationStyle"] = "Gui::BlenderNavigationStyle"
    keys = {}
    done = defaults.apply(p, lambda c, k: keys.setdefault(c, k) is not None)
    assert done == ["SyncView", "SketchEdgeColor", "FullyConstraintElementColor", "SketchVertexColor",
                    "UserSchema", "LineStandard", "CenterLineStyle"] and keys == {}
    assert p(defaults.TREEVIEW)["SyncView"] is False
    assert p(defaults.VIEW)["NavigationStyle"] == "Gui::BlenderNavigationStyle"
    assert p(PARAM_PATH)["DefaultsVersion"] == defaults.VERSION
    assert defaults.apply(p, None) == []


def test_upgrading_from_version_3_sets_mm_display_and_iso_lines():
    """第 4 版（平缝机实战卡点 10、11）：公差 0.005 按 mm 显示、工程图线型 ISO 128。"""
    p = FakeParams()
    p(PARAM_PATH)["DefaultsVersion"] = 3
    p(defaults.UNITS)["UserSchema"] = 0
    assert defaults.apply(p, None) == ["UserSchema", "LineStandard", "CenterLineStyle"]
    assert (p(defaults.UNITS)["UserSchema"], p(defaults.TD_STANDARDS)["LineStandard"], p(defaults.TD_DECOR)["CenterLineStyle"]) == (6, 2, 4)


def test_new_install_turns_off_tree_view_sync():
    p = FakeParams()
    defaults.apply(p, None)
    assert p(defaults.TREEVIEW)["SyncView"] is False


def test_gb_title_block_cells_follow_figure_a1():
    """格子按 GB/T 10609.1-2008 图 A.1 另抄一遍：中间 28 / 10 / 9 / 9，右边 17 / 18 / 12 / 9，审核在第 7 行。"""
    from wenquest import gbsheets

    cells = gbsheets._cells()
    by_field = {c[1]: c[3:7] for c in cells if c[1]}
    by_label = {c[0]: c[3:7] for c in cells if c[0] and c[0] not in ("张",)}
    assert by_field["material"] == (80, 0, 50, 28)
    assert by_label["阶段标记"] == (80, 28, 26, 10)
    assert by_label["重量"] == (106, 28, 12, 10) and by_label["比例"] == (118, 28, 12, 10)
    assert by_field["stage"] == (80, 38, 6.5, 9) and by_field["stage4"] == (99.5, 38, 6.5, 9)
    assert by_field["weight"] == (106, 38, 12, 9) and by_field["scale"] == (118, 38, 12, 9)
    assert by_label["共"][1:4:2] == (47, 9)
    assert by_field["company"] == (130, 0, 50, 17)
    assert by_field["title"] == (130, 17, 50, 18)
    assert by_field["drawing_number"] == (130, 35, 50, 12)
    assert (130, 47, 50, 9) in [c[3:7] for c in cells]  # 投影符号
    assert by_label["设计"][1] == 28 and by_label["审核"][1] == 42 and by_label["工艺"][1] == 49
    assert by_label["批准"] == (40, 49, 12, 7)
    assert by_label["标记"][1] == 21


def test_upgrading_from_version_2_sets_solidworks_sketch_colours():
    """第 3 版（细则-对标SW-15，2.2）：草图欠定义蓝、完全定义黑；第 2 版的老用户只补这三项。"""
    p = FakeParams()
    p(PARAM_PATH)["DefaultsVersion"] = 2
    p(defaults.TREEVIEW)["SyncView"] = True  # 用户自己改回来的
    done = defaults.apply(p, None)
    assert done == ["SketchEdgeColor", "FullyConstraintElementColor", "SketchVertexColor", "UserSchema", "LineStandard", "CenterLineStyle"]
    assert p(defaults.VIEW)["SketchEdgeColor"] == 0x0000FFFF and p(defaults.VIEW)["FullyConstraintElementColor"] == 0x000000FF
    assert p(defaults.TREEVIEW)["SyncView"] is True


def test_sketch_colours_override_only_freecad_theme_values():
    """FreeCAD 主题写的草图颜色换成 SolidWorks 的；用户自己挑的颜色不动。"""
    p = FakeParams()
    p(defaults.VIEW)["SketchEdgeColor"] = 556083711          # FreeCAD Light 主题原值
    p(defaults.VIEW)["FullyConstraintElementColor"] = 0x123456FF  # 用户自己挑的
    done = defaults.sketch_colours(p)
    assert "SketchEdgeColor" in done and "FullyConstraintElementColor" not in done
    assert p(defaults.VIEW)["SketchEdgeColor"] == defaults.SW_UNDER
    assert p(defaults.VIEW)["FullyConstraintElementColor"] == 0x123456FF
    assert defaults.sketch_colours(p) == []


def test_ccx_default_solver_becomes_spooles():
    """卡点 27：没写求解器的分析步补 SPOOLES；写了的、别的行不动。"""
    from wenquest.ccxfix import add_solver

    src = "*STEP\n*STATIC\n1.0,1.0\n*FREQUENCY, SOLVER=PASTIX\n*HEAT TRANSFER, STEADY STATE\n*NO ANALYSIS\n** *STATIC\n"
    assert add_solver(src) == ("*STEP\n*STATIC, SOLVER=SPOOLES\n1.0,1.0\n*FREQUENCY, SOLVER=PASTIX\n"
                               "*HEAT TRANSFER, STEADY STATE, SOLVER=SPOOLES\n*NO ANALYSIS\n** *STATIC\n")


# 印度国标 IS 919 (Part 2):1993（等同 ISO 286-2:1988，law.resource.org 公开）原表里逐格读出来的数，μm；
# GB/T 1800.2 采标 ISO 286-2，数值相同。尺寸取各段的上限或段内值。
FIT_CELLS = [
    (3, "j6", 4, -2), (6, "j5", 3, -2), (12, "j5", 5, -3), (18, "j6", 8, -3), (30, "j7", 13, -8), (50, "j6", 11, -5),
    (80, "j5", 6, -7), (120, "j6", 13, -9), (180, "j7", 22, -18), (315, "j6", 16, -16), (500, "j5", 7, -20),
    (12, "k5", 9, 1), (25, "k6", 15, 2), (45, "k5", 13, 2), (100, "k6", 25, 3), (250, "k7", 50, 4), (500, "k5", 32, 5),
    (40, "k8", 39, 0), (5, "m6", 12, 4), (60, "m6", 30, 11), (400, "m5", 46, 21), (500, "m6", 63, 23),
    (16, "n6", 23, 12), (200, "n5", 51, 31), (480, "n6", 80, 40),
    (6, "s6", 27, 19), (70, "s7", 89, 59), (450, "s6", 272, 232), (500, "s5", 279, 252),
    (30, "t6", 54, 41), (24, "u6", 54, 41), (110, "u7", 179, 144), (450, "t7", 393, 330),
    (3, "D9", 45, 20), (18, "D10", 120, 50), (50, "E9", 112, 50), (355, "E7", 182, 125), (500, "E8", 232, 135),
    (6, "M7", 0, -12), (30, "M8", 4, -29), (80, "M6", -5, -24), (300, "M6", -9, -41), (500, "M5", -16, -43),
    (3, "N9", -4, -29), (10, "N7", -4, -19), (50, "N9", 0, -62), (180, "N8", -4, -67), (500, "N7", -17, -80),
    (6, "P7", -8, -20), (18, "P6", -15, -26), (120, "P7", -24, -59), (250, "P8", -50, -122), (500, "P7", -45, -108),
]


def test_fit_limits_match_the_published_standard_tables():
    """细则-对标SW-27 验收 2：不少于 40 格，跨 3–500 mm，一格不差。"""
    from wenquest import fits

    assert len(FIT_CELLS) >= 40
    bad = [(s, c, fits.limits(s, c), (u, lo)) for s, c, u, lo in FIT_CELLS if fits.limits(s, c) != (u, lo)]
    assert not bad, bad
    # H、h、JS 由定义就能手算
    assert fits.limits(12, "H7") == (18, 0) and fits.limits(12, "h6") == (0, -11)
    assert fits.limits(25, "js6") == (6.5, -6.5) and fits.limits(25, "JS7") == (10.5, -10.5)


def test_fit_classes_outside_the_standard_are_refused():
    from wenquest import fits

    for size, code in ((12, "j8"), (20, "t6"), (12, "K9"), (501, "H7"), (0, "h6"), (12, "x6"), (12, "h4"), (12, "Js6"), (12, "")):
        assert fits.limits(size, code) is None, (size, code)
    assert "j5" in fits.codes(12, False) and "J5" not in fits.codes(12, True)
    assert "t6" not in fits.codes(20, False) and "t6" in fits.codes(28, False)


def test_licence_of_the_fit_table_source_is_shipped():
    import os

    import wenquest

    p = os.path.join(os.path.dirname(os.path.dirname(wenquest.__file__)), "licenses", "fit-calculator-MIT.txt")
    assert "MIT" in open(p, encoding="utf-8").read()


def test_gb_materials_twelve_grades_generated_and_sourced():
    """细则-对标SW-27 验收 3：12 种；卡片和生成程序一致；每个牌号在出处文件里有一行；查不到的格留空。"""
    import os

    from wenquest import gbmaterials as g

    assert g.GRADES == ["45", "40Cr", "Q235B", "Q345", "20CrMnTi", "GCr15", "HT200", "HT250", "QT500-7", "ZL104", "6061", "H62"]
    assert sorted(os.listdir(g.MATERIAL_DIR)) == sorted(x + ".FCMat" for x in g.GRADES)
    doc = os.path.join(os.path.dirname(__file__), "..", "..", "..", "docs", "对标实测", "国标", "材料.md")
    table = open(doc, encoding="utf-8").read() if os.path.exists(doc) else None
    for r in g.ROWS:
        with open(os.path.join(g.MATERIAL_DIR, r[0] + ".FCMat"), encoding="utf-8") as f:
            text = f.read()
        assert text == g.card(r), r[0]
        assert r[4] and 2000 < r[4] < 9000
        assert ("YoungsModulus" in text) == (r[5] is not None) and ("YieldStrength" in text) == (r[7] is not None)
        if table is not None:
            assert "| {} |".format(r[0]) in table, r[0]
    assert len({g.material_uuid(x) for x in g.GRADES}) == 12


def test_technical_requirements_are_numbered():
    from wenquest import techreq

    assert techreq.lines(["甲。", " ", "孔 ⌀8。"])[1:] == ["1. 甲。", "2. 孔 Ø8。"]
    assert techreq.lines(["甲。"])[1:] == ["甲。"] and len(techreq.lines([""])) == 1


def test_bundled_font_licence_is_shipped():
    import os

    import wenquest

    p = os.path.join(os.path.dirname(os.path.dirname(wenquest.__file__)), "licenses", "zhuque-fangsong-OFL.txt")
    assert "SIL OPEN FONT LICENSE" in open(p, encoding="utf-8").read()


def test_dxf_text_uses_autocad_codes():
    import sys
    import types

    fake = "FreeCAD" not in sys.modules
    if fake:
        sys.modules["FreeCAD"] = types.SimpleNamespace()
    try:
        from wenquest import dxfout
    finally:
        if fake:
            sys.modules.pop("FreeCAD")
            sys.modules.pop("wenquest.dxfout", None)
    assert dxfout.encode("⌀12±0.1 45° 中A") == "%%c12%%p0.1 45%%d \\U+4E2DA"
    assert [dxfout.dev_text(v) for v in (0.005, -0.003, 0, 0.0065, -0.1)] == ["+0.005", "-0.003", "0", "+0.0065", "-0.1"]
