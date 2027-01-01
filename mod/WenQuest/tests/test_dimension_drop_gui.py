"""智能尺寸放在哪里都放得下（细则-智能尺寸与英文界面 第一节，补丁 52）：别的视图、剖切符号、标题上放下不消失；
再点一次已选的边也是放下，点第二条边仍改成两边之间的尺寸。真鼠标点。"""
import pytest

pytestmark = pytest.mark.gui


@pytest.fixture
def sheet():
    import Part
    import walkui as U
    from fcutil import new_doc, pump

    from wenquest import newdoc
    from wenquest import removedsection as rs

    U.LOG.part("dimension")
    doc = new_doc("Drop")
    b = doc.addObject("Part::Feature", "Plate")
    b.Shape = Part.makeBox(60, 40, 10)
    doc.recompute()
    _, page = newdoc.new_drawing("GB_A3_Landscape_NoBinding.svg", doc=doc)

    def view(name, x):
        v = doc.addObject("TechDraw::DrawViewPart", name)
        page.addView(v)
        v.Source, v.Direction, v.XDirection = [b], (0, 0, 1), (1, 0, 0)
        v.ScaleType, v.Scale, v.X, v.Y = "Custom", 1, x, 180
        return v

    v = view("View", 130)
    other = view("Other", 290)
    m = doc.addObject("TechDraw::DrawViewSymbol", "CutMark")
    m.Symbol = rs._mark_svg("A", "up")
    page.addView(m)
    m.Owner, m.X, m.Y = v, 50, 0
    doc.recompute()
    pump(1.5)
    from PySide import QtCore

    U.sheet_view().centerOn(QtCore.QPointF(2100, -1800))       # 两个视图都挪进窗口：看不见的视图不重设线宽
    for _ in range(40):                        # 视图在后台算；刚启动时第一张图要多等一会儿
        w = _widths()
        if all(o.getVisibleEdges() for o in (v, other)) and len(w) == 8 and w[0] > 1:       # 边线也画好了
            break
        pump(0.5)
    return doc, page, v


def _edge(v, horizontal, sign):
    """视图里的上（下）边、右（左）边"""
    for i, e in enumerate(v.getVisibleEdges()):
        c, bb = e.CenterOfMass, e.BoundBox
        c.y = -c.y                             # getVisibleEdges 的 Y 朝下，图纸的 Y 朝上
        if horizontal and bb.YLength < 1e-6 and c.y * sign > 0 or not horizontal and bb.XLength < 1e-6 and c.x * sign > 0:
            return "Edge{}".format(i)
    raise AssertionError("没找到边")


def _dims(page):
    return [o for o in page.Views if o.isDerivedFrom("TechDraw::DrawViewDimension")]


def _start(v, *edges):
    import walkui as U

    U.pick(v, *edges)
    U.button("annotate", "TechDraw_Dimension")


SPOTS = {"blank": (210, 130), "other_view": (290, 180), "other_frame_corner": (261, 199), "other_caption": None,
         "cut_mark": (180, 180), "cut_mark_frame": (188, 172)}
CAPTION, EDGE, FACE, DIM = 65536 + 3, 65536 + 19, 65536 + 20, 65536 + 41     # 标题、边、面、尺寸（26.3 实测 items() 里的类型号）


def _widths():
    """图纸上所有边线的宽度（从细到粗）"""
    import walkui as U

    return sorted(round(i.pen().widthF(), 2) for i in U.sheet_view().scene().items() if i.type() == EDGE and hasattr(i, "pen"))


def _caption(x):
    """“Other”视图标题的中心（图纸坐标）；标题平时藏着，鼠标移过去才显示"""
    import walkui as U

    r = [i.sceneBoundingRect().center() for i in U.sheet_view().scene().items() if i.type() == CAPTION]
    r = [(p.x() / 10, -p.y() / 10) for p in r if abs(p.x() / 10 - x) < 40]
    assert r, "没找到标题"
    return r[0]


@pytest.mark.parametrize("where", SPOTS)
def test_a_dimension_can_be_dropped_anywhere(sheet, where):
    import walkui as U

    _, page, v = sheet
    x, y = SPOTS[where] or _caption(290)
    width = _widths()
    U.shot("before_" + where)
    assert len(width) == 8 and width[0] > 1, (width, U.sheet_view().transform().m11())      # 两个视图各 4 条粗边
    _start(v, _edge(v, True, 1))
    U.sheet_click(x, y)
    U.shot("drop_" + where)
    left = [i.type() for i in U.sheet_view().scene().selectedItems()]
    U.key("Escape")
    d = _dims(page)
    assert len(d) == 1, "放在{}上，尺寸没了".format(where)
    from PySide import QtCore

    at = [i.type() for i in U.sheet_view().scene().items(QtCore.QPointF(x * 10, -(y + 1) * 10))]        # 从上到下
    assert FACE not in at or at.index(DIM) < at.index(FACE), "数字被别的视图的面盖住了"
    assert _widths() == width, "放下以后视图的边线粗细变了"
    assert not left, "放下以后别的东西还选着，高亮盖住尺寸"
    assert d[0].References2D[0][0].Name == "View" and abs(d[0].getRawValue() - 60) < 1e-6
    # 数字就在落点（高度由鼠标定）
    assert abs(v.Y.Value + d[0].Y.Value - y) < 6, (v.Y.Value + d[0].Y.Value, y)
    assert [o.Name for o in page.Views if o.Name in ("View", "Other", "CutMark")] == ["View", "Other", "CutMark"]


EDGES = {"top": (140, 200), "bottom": (140, 160), "left": (100, 170), "right": (160, 170)}


def test_the_edge_helper_names_the_edge_under_the_mouse(sheet):
    """原来 _edge 上下颠倒：以为点的是第二条边，其实又点了同一条"""
    import FreeCADGui as Gui
    import walkui as U

    _, _, v = sheet
    for name, args in {"top": (True, 1), "bottom": (True, -1), "left": (False, -1), "right": (False, 1)}.items():
        Gui.Selection.clearSelection()
        U.sheet_click(*EDGES[name])
        assert [x.SubElementNames for x in Gui.Selection.getSelectionEx()] == [(_edge(v, *args),)], name
    Gui.Selection.clearSelection()


def test_clicking_the_same_edge_again_places_the_dimension_there(sheet):
    import walkui as U

    _, page, _ = sheet
    U.button("annotate", "TechDraw_Dimension")
    U.sheet_click(*EDGES["top"])
    U.sheet_click(150, 200)
    U.key("Escape")
    d = _dims(page)
    assert len(d) == 1 and d[0].Type == "DistanceX" and abs(d[0].getRawValue() - 60) < 1e-6, [(o.Type, o.getRawValue()) for o in d]


@pytest.mark.parametrize("first, second, value", [("top", "bottom", 40), ("bottom", "top", 40), ("left", "right", 60), ("right", "left", 60)])
@pytest.mark.parametrize("drop", [(210, 130), (290, 180)])
def test_a_second_edge_still_gives_the_distance_between_them(sheet, first, second, value, drop):
    import walkui as U

    _, page, _ = sheet
    U.button("annotate", "TechDraw_Dimension")
    U.sheet_click(*EDGES[first])
    U.sheet_click(*EDGES[second])
    U.sheet_click(*drop)                       # 空白处；别的视图上
    U.key("Escape")
    d = _dims(page)
    assert len(d) == 1 and d[0].Type == "Distance" and abs(d[0].getRawValue() - value) < 1e-6, [(o.Type, o.getRawValue()) for o in d]
    assert len(d[0].References2D[0][1]) == 2
