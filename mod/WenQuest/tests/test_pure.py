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


class FakeParams(dict):
    def __call__(self, path):
        return self.setdefault(path, FakeGroup())


def test_first_run_writes_solidworks_defaults():
    p = FakeParams()
    keys = {}
    done = defaults.apply(p, lambda c, k: keys.setdefault(c, k) is not None)
    assert p(defaults.GENERAL)["AutoloadModule"] == WORKBENCH
    assert p(defaults.VIEW)["NavigationStyle"] == "Gui::SolidWorksNavigationStyle"
    assert p(defaults.UNITS)["UserSchema"] == 0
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
