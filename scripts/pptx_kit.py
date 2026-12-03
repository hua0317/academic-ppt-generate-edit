#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pptx_kit.py — 纯标准库 PPTX（OOXML）读写工具包。

设计目标（评测容器零依赖）：
1. 模板继承：generate 模式以 case 提供的 target-template.pptx 为底包，
   仅新增 slide / notes / media 部件，绝不改写 slideMasters、slideLayouts、
   theme——模板字体、配色、页脚由母版体系自然继承。
2. 局部编辑：edit 模式对 starting-deck.pptx 只做部件级手术
   （改 a:t 文本、换 media 字节、增删 sldId），不触碰版式与主题。
3. 全部操作产出确定性 JSON 报告，供 evidence / compliance 链路复核。

仅使用 Python 标准库（zipfile / xml.etree / struct / shutil / re / json）。
"""

import copy
import json
import os
import re
import shutil
import struct
import zipfile
import xml.etree.ElementTree as ET

# ---------------------------------------------------------------- 命名空间

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "xhtml": "http://www.w3.org/1999/xhtml",
}
for _p, _u in NS.items():
    if _p not in ("rel", "ct", "xhtml"):
        ET.register_namespace(_p, _u)
ET.register_namespace("", NS["rel"])

REL_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
REL_SLIDELAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
REL_NOTESLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
REL_NOTESMASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster"
REL_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
REL_THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"

CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
CT_NOTES = "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"
CT_NMASTER = "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"

EMU_PER_INCH = 914400


def qn(tag):
    """'a:t' -> '{ns}t'"""
    pfx, local = tag.split(":", 1)
    return "{%s}%s" % (NS[pfx], local)


def emu(inches):
    return int(round(inches * EMU_PER_INCH))


def xml_bytes(root):
    """ElementTree -> bytes，带 standalone XML 声明（tostring 不支持 standalone 参数）。"""
    return (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' +
            ET.tostring(root))


def png_size(path):
    """从 PNG 文件头读取 (width, height)（标准库实现）。"""
    with open(path, "rb") as fh:
        sig = fh.read(24)
    if sig[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file: %s" % path)
    w, h = struct.unpack(">II", sig[16:24])
    return w, h


# ---------------------------------------------------------------- 包级读取

class Pkg:
    """一个 .pptx 包的内存表示：parts = 路径 -> bytes。"""

    def __init__(self, path):
        self.path = path
        self.parts = {}
        with zipfile.ZipFile(path, "r") as zf:
            for name in zf.namelist():
                self.parts[name] = zf.read(name)
        self.report = {"package": path, "added_parts": [], "changed_parts": [],
                       "untouched_master_parts": []}

    # -- 基础工具 ---------------------------------------------------
    def read_xml(self, name):
        return ET.fromstring(self.parts[name])

    def write_xml(self, name, root, changed=True):
        self.parts[name] = xml_bytes(root)
        if changed and name not in self.report["changed_parts"]:
            self.report["changed_parts"].append(name)

    def has(self, name):
        return name in self.parts

    def add_part(self, name, data):
        self.parts[name] = data
        if name not in self.report["added_parts"]:
            self.report["added_parts"].append(name)

    def save(self, out_path):
        """重写 zip（避免重复条目），保留原部件顺序后追加新部件。
        条目时间戳固定为 1980-01-01（zip 纪元）：同输入重建字节一致，
        支撑版本协议的字节级 diff 与可复跑核验。"""
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, data in self.parts.items():
                zi = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o600 << 16
                zf.writestr(zi, data)
        self.report["saved_as"] = out_path

    # -- 结构发现 ---------------------------------------------------
    def presentation(self):
        return self.read_xml("ppt/presentation.xml")

    def content_types_root(self):
        return self.read_xml("[Content_Types].xml")

    def pres_rels_root(self):
        return self.read_xml("ppt/_rels/presentation.xml.rels")

    def slide_part_names(self):
        """按 presentation.xml 的 sldIdLst 顺序返回 slide 部件名。"""
        rels = self.pres_rels_root()
        relmap = {}
        for rel in rels:
            relmap[rel.get("Id")] = rel.get("Target")
        out = []
        lst = self.presentation().find(qn("p:sldIdLst"))
        if lst is not None:
            for sid in lst:
                tgt = relmap.get(sid.get(qn("r:id")))
                if tgt:
                    out.append("ppt/" + tgt if not tgt.startswith("/")
                               else tgt.lstrip("/"))
        return out

    def slide_size(self):
        sldSz = self.presentation().find(qn("p:sldSz"))
        return (int(sldSz.get("cx")), int(sldSz.get("cy")))

    def next_slide_part_name(self):
        nums = []
        for name in self.parts:
            m = re.match(r"ppt/slides/slide(\d+)\.xml$", name)
            if m:
                nums.append(int(m.group(1)))
        return "ppt/slides/slide%d.xml" % (max(nums) + 1 if nums else 1)

    def next_media_name(self, ext):
        nums = []
        for name in self.parts:
            m = re.match(r"ppt/media/image(\d+)\." + re.escape(ext) + "$",
                         name)
            if m:
                nums.append(int(m.group(1)))
        return "ppt/media/image%d.%s" % (max(nums) + 1 if nums else 1, ext)

    def next_rid(self, rels_root):
        nums = [0]
        for rel in rels_root:
            m = re.match(r"rId(\d+)$", rel.get("Id") or "")
            if m:
                nums.append(int(m.group(1)))
        return "rId%d" % (max(nums) + 1)

    def max_shape_id(self, slide_root):
        ids = [1]
        for el in slide_root.iter():
            if el.tag == qn("p:cNvPr"):
                try:
                    ids.append(int(el.get("id")))
                except (TypeError, ValueError):
                    pass
        return max(ids)

    # -- 版式（layout）信息 -----------------------------------------
    def layout_part_for_slide(self, slide_part):
        rels_name = slide_part.replace("slides/", "slides/_rels/") + ".rels"
        if rels_name not in self.parts:
            return None
        rels = ET.fromstring(self.parts[rels_name])
        for rel in rels:
            if rel.get("Type") == REL_SLIDELAYOUT:
                tgt = rel.get("Target")
                return os.path.normpath(
                    os.path.join(os.path.dirname(slide_part), tgt)).replace("\\", "/")
        return None

    def layout_placeholders(self, layout_part):
        """返回 [{type, idx, name, x, y, cx, cy}]（坐标取 layout 中的显式 xfrm，
        未显式给出时沿继承链向上找 master）。"""
        root = self.read_xml(layout_part)
        out = []
        spTree = root.find(qn("p:cSld")).find(qn("p:spTree"))
        for sp in spTree:
            if sp.tag not in (qn("p:sp"), qn("p:pic"), qn("p:graphicFrame"),
                              qn("p:grpSp"), qn("p:cxnSp")):
                continue
            nv = sp.find(qn("p:nvSpPr")) or sp.find(qn("p:nvPicPr")) or \
                 sp.find(qn("p:nvGraphicFramePr")) or sp.find(qn("p:nvGrpSpPr"))
            if nv is None:
                continue
            nvPr = nv.find(qn("p:nvPr"))
            if nvPr is None:
                continue
            ph = nvPr.find(qn("p:ph"))
            cnv = nv.find(qn("p:cNvPr"))
            xfrm = None
            spPr = sp.find(qn("p:spPr"))
            if spPr is not None:
                xfrm = spPr.find(qn("a:xfrm"))
            box = None
            if xfrm is not None:
                off = xfrm.find(qn("a:off"))
                ext = xfrm.find(qn("a:ext"))
                if off is not None and ext is not None:
                    box = (int(off.get("x")), int(off.get("y")),
                           int(ext.get("cx")), int(ext.get("cy")))
            if box is None:
                box = self._master_box_for_ph(layout_part, ph)
            out.append({
                "type": ph.get("type", "body") if ph is not None else None,
                "idx": ph.get("idx") if ph is not None else None,
                "name": cnv.get("name") if cnv is not None else "",
                "box": box,
            })
        return out

    def _master_box_for_ph(self, layout_part, ph):
        """placeholder 无显式坐标时到 master 找同名/同 idx/同 type 的占位。"""
        rels_name = layout_part.replace("slideLayouts/", "slideLayouts/_rels/") + ".rels"
        if rels_name not in self.parts:
            return None
        rels = ET.fromstring(self.parts[rels_name])
        master = None
        for rel in rels:
            if rel.get("Type").endswith("/slideMaster"):
                master = os.path.normpath(
                    os.path.join(os.path.dirname(layout_part),
                                 rel.get("Target"))).replace("\\", "/")
        if master is None or master not in self.parts:
            return None
        mroot = self.read_xml(master)
        mtree = mroot.find(qn("p:cSld")).find(qn("p:spTree"))
        want_idx = ph.get("idx") if ph is not None else None
        want_type = (ph.get("type", "body") if ph is not None else None)
        for sp in mtree:
            if sp.tag != qn("p:sp"):
                continue
            nvPr = sp.find(qn("p:nvSpPr")).find(qn("p:nvPr"))
            mph = nvPr.find(qn("p:ph"))
            if mph is None:
                continue
            if want_idx is not None and mph.get("idx") == want_idx:
                pass
            elif (mph.get("type", "body") == want_type) and want_idx is None:
                pass
            elif mph.get("type", "body") == want_type and \
                    mph.get("idx") == want_idx:
                pass
            else:
                continue
            spPr = sp.find(qn("p:spPr"))
            if spPr is None:
                continue
            xfrm = spPr.find(qn("a:xfrm"))
            if xfrm is None:
                continue
            off = xfrm.find(qn("a:off"))
            ext = xfrm.find(qn("a:ext"))
            if off is not None and ext is not None:
                return (int(off.get("x")), int(off.get("y")),
                        int(ext.get("cx")), int(ext.get("cy")))
        return None

    def list_layouts(self):
        """返回 [{part, name, placeholders:[...]}]。"""
        out = []
        for name in sorted(self.parts):
            if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", name):
                root = self.read_xml(name)
                cSld = root.find(qn("p:cSld"))
                lname = cSld.get("name") if cSld is not None else ""
                out.append({"part": name, "name": lname,
                            "placeholders": self.layout_placeholders(name)})
        return out


# ---------------------------------------------------------------- XML 构件

def _sp_common_nv(shape_id, name, ph_type=None, ph_idx=None, no_grp=True):
    nvSpPr = ET.Element(qn("p:nvSpPr"))
    cNvPr = ET.SubElement(nvSpPr, qn("p:cNvPr"))
    cNvPr.set("id", str(shape_id))
    cNvPr.set("name", name)
    cNvSpPr = ET.SubElement(nvSpPr, qn("p:cNvSpPr"))
    if no_grp:
        ET.SubElement(cNvSpPr, qn("a:spLocks")).set("noGrp", "1")
    nvPr = ET.SubElement(nvSpPr, qn("p:nvPr"))
    if ph_type is not None:
        ph = ET.SubElement(nvPr, qn("p:ph"))
        ph.set("type", ph_type)
        if ph_idx is not None:
            ph.set("idx", str(ph_idx))
    return nvSpPr


def _tx_body(paragraphs, autofit=True):
    """paragraphs: [str] 或 [{text, lvl, bullet}]"""
    txBody = ET.Element(qn("p:txBody"))
    bodyPr = ET.SubElement(txBody, qn("a:bodyPr"))
    bodyPr.set("wrap", "square")
    if autofit:
        ET.SubElement(bodyPr, qn("a:normAutofit"))
    ET.SubElement(txBody, qn("a:lstStyle"))
    for para in paragraphs:
        if isinstance(para, str):
            para = {"text": para}
        ap = ET.SubElement(txBody, qn("a:p"))
        lvl = para.get("lvl", 0)
        if lvl:
            pPr = ET.SubElement(ap, qn("a:pPr"))
            pPr.set("lvl", str(lvl))
        run = ET.SubElement(ap, qn("a:r"))
        rPr = ET.SubElement(run, qn("a:rPr"))
        rPr.set("lang", para.get("lang", "zh-CN"))
        rPr.set("dirty", "0")
        if para.get("sz"):  # 字号（pt），溢出自动缩排用
            rPr.set("sz", str(int(round(para["sz"] * 100))))
        if para.get("color"):  # 图注灰字等
            fill = ET.SubElement(rPr, qn("a:solidFill"))
            clr = ET.SubElement(fill, qn("a:srgbClr"))
            clr.set("val", para["color"])
        t = ET.SubElement(run, qn("a:t"))
        t.text = para["text"]
        end = ET.SubElement(ap, qn("a:endParaRPr"))
        end.set("lang", para.get("lang", "zh-CN"))
        if para.get("sz"):
            end.set("sz", str(int(round(para["sz"] * 100))))
    return txBody


def make_text_placeholder(shape_id, name, ph_type, ph_idx, paragraphs, box=None):
    sp = ET.Element(qn("p:sp"))
    sp.append(_sp_common_nv(shape_id, name, ph_type, ph_idx))
    spPr = ET.SubElement(sp, qn("p:spPr"))
    if box is not None:
        xfrm = ET.SubElement(spPr, qn("a:xfrm"))
        off = ET.SubElement(xfrm, qn("a:off"))
        off.set("x", str(box[0])); off.set("y", str(box[1]))
        ext = ET.SubElement(xfrm, qn("a:ext"))
        ext.set("cx", str(box[2])); ext.set("cy", str(box[3]))
    geom = ET.SubElement(spPr, qn("a:prstGeom"))
    geom.set("prst", "rect")
    ET.SubElement(geom, qn("a:avLst"))
    sp.append(_tx_body(paragraphs))
    return sp


def make_textbox(shape_id, name, paragraphs, box):
    """自由文本框（无占位符），坐标显式给定。"""
    sp = ET.Element(qn("p:sp"))
    sp.append(_sp_common_nv(shape_id, name, None, None, no_grp=False))
    spPr = ET.SubElement(sp, qn("p:spPr"))
    xfrm = ET.SubElement(spPr, qn("a:xfrm"))
    off = ET.SubElement(xfrm, qn("a:off"))
    off.set("x", str(box[0])); off.set("y", str(box[1]))
    ext = ET.SubElement(xfrm, qn("a:ext"))
    ext.set("cx", str(box[2])); ext.set("cy", str(box[3]))
    geom = ET.SubElement(spPr, qn("a:prstGeom"))
    geom.set("prst", "rect")
    ET.SubElement(geom, qn("a:avLst"))
    sp.append(_tx_body(paragraphs))
    return sp


def make_picture(shape_id, name, rid, png_path, box):
    """box=(x,y,cx,cy) 已按纵横比适配。caption 走 descr 属性留证。"""
    pic = ET.Element(qn("p:pic"))
    nvPicPr = ET.SubElement(pic, qn("p:nvPicPr"))
    cNvPr = ET.SubElement(nvPicPr, qn("p:cNvPr"))
    cNvPr.set("id", str(shape_id))
    cNvPr.set("name", name)
    cNvPicPr = ET.SubElement(nvPicPr, qn("p:cNvPicPr"))
    ET.SubElement(cNvPicPr, qn("a:picLocks")).set("noChangeAspect", "1")
    ET.SubElement(nvPicPr, qn("p:nvPr"))
    blipFill = ET.SubElement(pic, qn("p:blipFill"))
    blip = ET.SubElement(blipFill, qn("a:blip"))
    blip.set(qn("r:embed"), rid)
    stretch = ET.SubElement(blipFill, qn("a:stretch"))
    ET.SubElement(stretch, qn("a:fillRect"))
    spPr = ET.SubElement(pic, qn("p:spPr"))
    xfrm = ET.SubElement(spPr, qn("a:xfrm"))
    off = ET.SubElement(xfrm, qn("a:off"))
    off.set("x", str(box[0])); off.set("y", str(box[1]))
    ext = ET.SubElement(xfrm, qn("a:ext"))
    ext.set("cx", str(box[2])); ext.set("cy", str(box[3]))
    geom = ET.SubElement(spPr, qn("a:prstGeom"))
    geom.set("prst", "rect")
    ET.SubElement(geom, qn("a:avLst"))
    return pic


def new_slide_root(name=""):
    # 命名空间声明由 register_namespace 序列化时自动生成
    sld = ET.Element(qn("p:sld"))
    cSld = ET.SubElement(sld, qn("p:cSld"))
    if name:
        cSld.set("name", name)
    spTree = ET.SubElement(cSld, qn("p:spTree"))
    nvGrp = ET.SubElement(spTree, qn("p:nvGrpSpPr"))
    cNvPr = ET.SubElement(nvGrp, qn("p:cNvPr"))
    cNvPr.set("id", "1"); cNvPr.set("name", "")
    ET.SubElement(nvGrp, qn("p:cNvGrpSpPr"))
    ET.SubElement(nvGrp, qn("p:nvPr"))
    grpPr = ET.SubElement(spTree, qn("p:grpSpPr"))
    xfrm = ET.SubElement(grpPr, qn("a:xfrm"))
    ET.SubElement(xfrm, qn("a:off")).set("x", "0") or xfrm.find(qn("a:off")).set("y", "0")
    ET.SubElement(xfrm, qn("a:ext")).set("cx", "0") or xfrm.find(qn("a:ext")).set("cy", "0")
    ET.SubElement(xfrm, qn("a:chOff")).set("x", "0") or xfrm.find(qn("a:chOff")).set("y", "0")
    ET.SubElement(xfrm, qn("a:chExt")).set("cx", "0") or xfrm.find(qn("a:chExt")).set("cy", "0")
    ET.SubElement(sld, qn("p:clrMapOvr")).append(
        ET.Element(qn("a:masterClrMapping")))
    return sld, spTree


def rels_root():
    # 依赖 ET.register_namespace("", rel) 输出默认命名空间，禁止再手写 xmlns
    return ET.Element("Relationships")


def add_rel(root, rid, rtype, target):
    rel = ET.SubElement(root, "{%s}Relationship" % NS["rel"])
    rel.set("Id", rid)
    rel.set("Type", rtype)
    rel.set("Target", target)
    return rel


def ensure_content_types(pkg):
    """确保 png 默认类型与 slide/notesSlide override 机制可用。"""
    root = pkg.content_types_root()
    png_ok = False
    for d in root:
        if d.tag == "{%s}Default" % NS["ct"] and d.get("Extension") == "png":
            png_ok = True
    if not png_ok:
        d = ET.Element("{%s}Default" % NS["ct"])
        d.set("Extension", "png")
        d.set("ContentType", "image/png")
        root.insert(0, d)
    pkg.write_xml("[Content_Types].xml", root)


def add_override(pkg, part_name, ctype):
    root = pkg.content_types_root()
    for o in root:
        if o.tag == "{%s}Override" % NS["ct"] and o.get("PartName") == part_name:
            return
    o = ET.SubElement(root, "{%s}Override" % NS["ct"])
    o.set("PartName", part_name)
    o.set("ContentType", ctype)
    pkg.write_xml("[Content_Types].xml", root)


# ---------------------------------------------------------------- 备注页

NOTES_MASTER_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notesMaster xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>
      <a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/>
      <p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
      <p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="838200" y="4400550"/>
        <a:ext cx="5486400" cy="4114800"/></a:xfrm>
        <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" dirty="0"/>
        <a:t></a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>
  </p:spTree></p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1"
    accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5"
    accent6="accent6" hlink="hlink" folHlink="folHlink"/>
</p:notesMaster>""".format(**NS)


def _ensure_notes_master(pkg):
    """包内没有 notesMaster 时补一个最小部件（不改任何已有母版）。"""
    nmaster = "ppt/notesMasters/notesMaster1.xml"
    if pkg.has(nmaster):
        return nmaster
    pkg.add_part(nmaster, NOTES_MASTER_XML.encode("utf-8"))
    # rels: notesMaster -> theme1
    rels = rels_root()
    theme = "theme1.xml"
    add_rel(rels, "rId1", REL_THEME, "../theme/" + theme)
    pkg.add_part("ppt/notesMasters/_rels/notesMaster1.xml.rels",
                 xml_bytes(rels))
    add_override(pkg, "/ppt/notesMasters/notesMaster1.xml", CT_NMASTER)
    # presentation.xml: notesMasterIdLst
    pres = pkg.presentation()
    if pres.find(qn("p:notesMasterIdLst")) is None:
        lst = ET.Element(qn("p:notesMasterIdLst"))
        el = ET.SubElement(lst, qn("p:notesMasterId"))
        el.set(qn("r:id"), "rIdNotesMaster")
        pres.insert(0, lst)
        # 真实 r:id：占用 presentation rels
        prels = pkg.pres_rels_root()
        rid = pkg.next_rid(prels)
        el.set(qn("r:id"), rid)
        add_rel(prels, rid, REL_NOTESMASTER,
                "notesMasters/notesMaster1.xml")
        pkg.write_xml("ppt/_rels/presentation.xml.rels", prels)
    pkg.write_xml("ppt/presentation.xml", pres)
    return nmaster


def add_notes_slide(pkg, slide_part, paragraphs):
    """给 slide_part 挂备注页；已有备注页则就地替换文本（不重复挂接）。
    返回 notes 部件名。"""
    _ensure_notes_master(pkg)
    srels_name = slide_part.replace("slides/", "slides/_rels/") + ".rels"
    if pkg.has(srels_name):
        srels = ET.fromstring(pkg.parts[srels_name])
        for rel in srels:
            if rel.get("Type") == REL_NOTESLIDE:
                npart = os.path.normpath(
                    os.path.join(os.path.dirname(slide_part),
                                 rel.get("Target"))).replace("\\", "/")
                if pkg.has(npart):
                    nroot = pkg.read_xml(npart)
                    el = find_slide_shape_by_ph(nroot, ph_type="body")
                    if el is not None:
                        set_shape_text(el, paragraphs)
                    else:
                        nroot.find(qn("p:cSld")).find(qn("p:spTree")).append(
                            make_text_placeholder(
                                pkg.max_shape_id(nroot) + 1,
                                "Notes Placeholder", "body", 1, paragraphs))
                    pkg.write_xml(npart, nroot)
                    return npart
    srels = ET.fromstring(pkg.parts[srels_name]) if pkg.has(srels_name) \
        else rels_root()
    nums = [int(re.match(r"ppt/notesSlides/notesSlide(\d+)\.xml$", n).group(1))
            for n in pkg.parts
            if re.match(r"ppt/notesSlides/notesSlide(\d+)\.xml$", n)]
    nnum = max(nums) + 1 if nums else 1
    npart = "ppt/notesSlides/notesSlide%d.xml" % nnum
    nrels = "ppt/notesSlides/_rels/notesSlide%d.xml.rels" % nnum

    notes = ET.Element(qn("p:notes"))
    # 命名空间声明由 register_namespace 序列化时自动生成
    cSld = ET.SubElement(notes, qn("p:cSld"))
    spTree = ET.SubElement(cSld, qn("p:spTree"))
    nvGrp = ET.SubElement(spTree, qn("p:nvGrpSpPr"))
    ET.SubElement(nvGrp, qn("p:cNvPr")).set("id", "1")
    nvGrp.find(qn("p:cNvPr")).set("name", "")
    ET.SubElement(nvGrp, qn("p:cNvGrpSpPr"))
    ET.SubElement(nvGrp, qn("p:nvPr"))
    grpPr = ET.SubElement(spTree, qn("p:grpSpPr"))
    xfrm = ET.SubElement(grpPr, qn("a:xfrm"))
    for tag, x, y in (("a:off", "0", "0"), ("a:ext", "0", "0"),
                      ("a:chOff", "0", "0"), ("a:chExt", "0", "0")):
        el = ET.SubElement(xfrm, qn(tag))
        el.set("x" if "off" in tag or "Off" in tag else "cx", x)
        el.set("y" if "off" in tag or "Off" in tag else "cy", y)
    sp = make_text_placeholder(2, "Notes Placeholder", "body", 1, paragraphs)
    spTree.append(sp)
    ET.SubElement(notes, qn("p:clrMapOvr")).append(
        ET.Element(qn("a:masterClrMapping")))
    pkg.add_part(npart, xml_bytes(notes))
    # notes rels -> slide
    nroot = rels_root()
    add_rel(nroot, "rId1", REL_SLIDE,
            "../../" + slide_part.replace("ppt/", ""))
    pkg.add_part(nrels, xml_bytes(nroot))
    # slide rels -> notesSlide
    rid = pkg.next_rid(srels)
    add_rel(srels, rid, REL_NOTESLIDE,
            "../notesSlides/notesSlide%d.xml" % nnum)
    pkg.write_xml(srels_name, srels)
    add_override(pkg, "/" + npart, CT_NOTES)
    return npart


# ---------------------------------------------------------------- 新增页

def append_slide(pkg, layout_part, shapes, slide_name=""):
    """在包末尾追加一页：slide 部件 + rels + 注册。
    shapes: [ET.Element]（占位符 / 文本框 / 图片，图片需先 register_image）
    返回 slide 部件名。"""
    spart = pkg.next_slide_part_name()
    snum = int(re.match(r"ppt/slides/slide(\d+)\.xml$", spart).group(1))
    root, spTree = new_slide_root(slide_name)
    sid = 2
    for sh in shapes:
        nv = sh.find(qn("p:nvSpPr")) or sh.find(qn("p:nvPicPr"))
        cnv = nv.find(qn("p:cNvPr"))
        cnv.set("id", str(sid))
        sid += 1
        spTree.append(sh)
    pkg.add_part(spart, xml_bytes(root))
    # slide rels -> layout
    srels = rels_root()
    add_rel(srels, "rId1", REL_SLIDELAYOUT,
            "../slideLayouts/" + os.path.basename(layout_part))
    pkg.add_part("ppt/slides/_rels/slide%d.xml.rels" % snum,
                 xml_bytes(srels))
    add_override(pkg, "/" + spart, CT_SLIDE)
    # presentation.xml 注册
    pres = pkg.presentation()
    prels = pkg.pres_rels_root()
    rid = pkg.next_rid(prels)
    add_rel(prels, rid, REL_SLIDE, "slides/slide%d.xml" % snum)
    pkg.write_xml("ppt/_rels/presentation.xml.rels", prels)
    lst = pres.find(qn("p:sldIdLst"))
    max_id = 255
    for el in lst:
        try:
            max_id = max(max_id, int(el.get("id")))
        except (TypeError, ValueError):
            pass
    sid_el = ET.SubElement(lst, qn("p:sldId"))
    sid_el.set("id", str(max_id + 1))
    sid_el.set(qn("r:id"), rid)
    pkg.write_xml("ppt/presentation.xml", pres)
    return spart


def register_image(pkg, png_path):
    """把 PNG 复制进包，返回 (media 部件名, rid 占位名)。"""
    ext = os.path.splitext(png_path)[1].lstrip(".").lower()
    mpart = pkg.next_media_name(ext)
    with open(png_path, "rb") as fh:
        pkg.add_part(mpart, fh.read())
    return mpart


def attach_image_to_slide(pkg, slide_part, media_part, rid):
    """slide rels 登记图片关系。"""
    srels_name = slide_part.replace("slides/", "slides/_rels/") + ".rels"
    srels = ET.fromstring(pkg.parts[srels_name]) if pkg.has(srels_name) \
        else rels_root()
    add_rel(srels, rid, REL_IMAGE, "../media/" + os.path.basename(media_part))
    pkg.write_xml(srels_name, srels)


def fit_box(img_w, img_h, slot):
    """把 (img_w, img_h) 按比例适配进 slot=(x,y,cx,cy)，居中，返回 box。"""
    sx = slot[2] / float(img_w)
    sy = slot[3] / float(img_h)
    s = min(sx, sy)
    cx = int(img_w * s)
    cy = int(img_h * s)
    x = slot[0] + (slot[2] - cx) // 2
    y = slot[1] + (slot[3] - cy) // 2
    return (x, y, cx, cy)


# ---------------------------------------------------------------- 文本溢出估算

def estimate_overflow(box, paragraphs, base_font_pt=18, line_spacing=1.2):
    """粗估文本是否超出占位框。返回 (need_h_emu, box_h_emu, overflow)。
    宽度估算：CJK 字符宽≈字号 pt；西文≈0.52*字号 pt。"""
    if box is None:
        return (0, 0, False)
    _, _, cx, cy = box
    box_w_in = cx / EMU_PER_INCH
    box_h_in = cy / EMU_PER_INCH
    total_h_pt = 0.0
    for para in paragraphs:
        if isinstance(para, str):
            text, lvl = para, 0
        else:
            text, lvl = para.get("text", ""), para.get("lvl", 0)
        fs = base_font_pt * (1.0 - 0.08 * lvl)
        cpl = max(1, int(box_w_in * 72.0 / fs))
        lines = 0
        for seg in text.split("\n"):
            w = sum(1.0 if ord(ch) > 0x2E7F else 0.52 for ch in seg)
            lines += max(1, -(-w // cpl))
        total_h_pt += lines * fs * line_spacing + 4
    need_in = total_h_pt / 72.0
    return (int(need_in * EMU_PER_INCH), cy, need_in > box_h_in * 0.98)


# ---------------------------------------------------------------- 编辑操作

def find_slide_shape_by_ph(slide_root, ph_type=None, ph_idx=None, name=None):
    """在 slide 根中按占位符类型/idx 或形状名找 sp/pic，返回元素或 None。"""
    spTree = slide_root.find(qn("p:cSld")).find(qn("p:spTree"))
    for el in spTree:
        if el.tag not in (qn("p:sp"), qn("p:pic"), qn("p:graphicFrame")):
            continue
        nv = el.find(qn("p:nvSpPr")) or el.find(qn("p:nvPicPr")) or \
             el.find(qn("p:nvGraphicFramePr"))
        if nv is None:
            continue
        cnv = nv.find(qn("p:cNvPr"))
        nvPr = nv.find(qn("p:nvPr"))
        ph = nvPr.find(qn("p:ph")) if nvPr is not None else None
        if name is not None and cnv is not None and cnv.get("name") == name:
            return el
        if ph is not None:
            t = ph.get("type", "body")
            i = ph.get("idx")
            if ph_type is not None and ph_idx is not None:
                if t == ph_type and i == str(ph_idx):
                    return el
            elif ph_type is not None and t == ph_type:
                return el
            elif ph_idx is not None and i == str(ph_idx):
                return el
    return None


def set_shape_text(shape_el, paragraphs):
    """替换 sp 的全部段落文本，保留占位符身份与 spPr；返回旧文本。"""
    txBody = shape_el.find(qn("p:txBody"))
    if txBody is None:
        raise ValueError("shape has no txBody")
    old = "".join(t.text or "" for t in txBody.iter(qn("a:t")))
    parent = txBody.getparent() if hasattr(txBody, "getparent") else None
    # ElementTree 无 getparent：重建 txBody 于原位置
    children = list(shape_el)
    idx = children.index(txBody)
    shape_el.remove(txBody)
    shape_el.insert(idx, _tx_body(paragraphs))
    return old


def get_shape_text(shape_el):
    txBody = shape_el.find(qn("p:txBody"))
    if txBody is None:
        return ""
    return "\n".join("".join(t.text or "" for t in p.iter(qn("a:t")))
                     for p in txBody.findall(qn("a:p")))


def slide_image_rids(slide_part_root, pkg):
    """slide 中所有 a:blip 的 r:embed -> slide rels 目标 media 部件。"""
    srels_name = None
    out = []
    for blip in slide_part_root.iter(qn("a:blip")):
        rid = blip.get(qn("r:embed"))
        if rid:
            out.append(rid)
    return out


def resolve_media_by_rid(pkg, slide_part, rid):
    srels_name = slide_part.replace("slides/", "slides/_rels/") + ".rels"
    if not pkg.has(srels_name):
        return None
    rels = ET.fromstring(pkg.parts[srels_name])
    for rel in rels:
        if rel.get("Id") == rid and rel.get("Type") == REL_IMAGE:
            return os.path.normpath(
                os.path.join(os.path.dirname(slide_part),
                             rel.get("Target"))).replace("\\", "/")
    return None


def replace_slide_image(pkg, slide_part, rid, new_png):
    """按 blip rid 原位替换 media 字节：几何、关系、母版全部不动。"""
    media = resolve_media_by_rid(pkg, slide_part, rid)
    if media is None:
        raise KeyError("rid %s not an image rel of %s" % (rid, slide_part))
    with open(new_png, "rb") as fh:
        pkg.parts[media] = fh.read()
    if media not in pkg.report["changed_parts"]:
        pkg.report["changed_parts"].append(media)
    return media


def delete_slides(pkg, slide_parts):
    """删除指定 slide：sldIdLst 条目、presentation 关系、部件、slide rels、
    其 notesSlide 部件与 content-type override。母版/版式/主题不动。"""
    doomed = set(slide_parts)
    pres = pkg.presentation()
    prels = pkg.pres_rels_root()
    relmap = {rel.get("Id"): rel.get("Target") for rel in prels}
    lst = pres.find(qn("p:sldIdLst"))
    removed_parts = []
    doomed_rids = set()
    for sid in list(lst):
        tgt = relmap.get(sid.get(qn("r:id")))
        full = ("ppt/" + tgt) if tgt and not tgt.startswith("/") \
            else (tgt or "").lstrip("/")
        if full in doomed:
            doomed_rids.add(sid.get(qn("r:id")))
            lst.remove(sid)
    pkg.write_xml("ppt/presentation.xml", pres)
    # 删除 presentation rels 中指向 doomed slide 的关系
    for rel in list(prels):
        if rel.get("Id") in doomed_rids:
            prels.remove(rel)
    pkg.write_xml("ppt/_rels/presentation.xml.rels", prels)
    # 收集各 slide 的 notesSlide 部件
    extra = []
    for part in doomed:
        srels_name = part.replace("slides/", "slides/_rels/") + ".rels"
        if pkg.has(srels_name):
            srels = ET.fromstring(pkg.parts[srels_name])
            for rel in srels:
                if rel.get("Type") == REL_NOTESLIDE:
                    nfull = os.path.normpath(
                        os.path.join(os.path.dirname(part),
                                     rel.get("Target"))).replace("\\", "/")
                    extra.append(nfull)
                    extra.append(nfull.replace("notesSlides/",
                                               "notesSlides/_rels/") + ".rels")
    # 删除部件与 content-type override（slide 与其 notesSlide 一并清理，
    # 防止悬空 override 触发严格解析器的修复提示）
    all_doomed = list(doomed) + [p for p in extra if p.endswith(".xml")]
    ct_root = pkg.content_types_root()
    doomed_overrides = {"/" + p for p in all_doomed}
    for rel in list(ct_root):
        if rel.tag == "{%s}Override" % NS["ct"] and \
                rel.get("PartName") in doomed_overrides:
            ct_root.remove(rel)
    pkg.write_xml("[Content_Types].xml", ct_root)
    for part in list(doomed) + extra:
        for suffix in (part, part.replace("slides/", "slides/_rels/") + ".rels"
                       if "/slides/" in part and "/_rels/" not in part else None):
            if suffix and pkg.has(suffix):
                del pkg.parts[suffix]
                removed_parts.append(suffix)
    return removed_parts


def reorder_slides(pkg, slide_parts_in_order):
    """按给定 slide 部件顺序重排 sldIdLst。"""
    pres = pkg.presentation()
    prels = pkg.pres_rels_root()
    relmap = {rel.get("Id"): rel.get("Target") for rel in prels}
    lst = pres.find(qn("p:sldIdLst"))
    entries = []
    for sid in list(lst):
        entries.append(sid)
    def key(el):
        tgt = relmap.get(el.get(qn("r:id"))) or ""
        full = "ppt/" + tgt if not tgt.startswith("/") else tgt.lstrip("/")
        if full in slide_parts_in_order:
            return slide_parts_in_order.index(full)
        return len(slide_parts_in_order) + entries.index(el)
    for el in list(lst):
        lst.remove(el)
    for el in sorted(entries, key=key):
        lst.append(el)
    pkg.write_xml("ppt/presentation.xml", pres)


# ---------------------------------------------------------------- 总入口

def inspect_package(path):
    """模板/起始稿体检：slide 尺寸、母版/版式清单、占位符、已有页、字体主题。"""
    pkg = Pkg(path)
    pres = pkg.presentation()
    sldSz = pres.find(qn("p:sldSz"))
    fonts = None
    theme_parts = sorted(n for n in pkg.parts
                         if re.match(r"ppt/theme/theme\d+\.xml$", n))
    if theme_parts:
        troot = pkg.read_xml(theme_parts[0])
        te = troot.find(qn("a:themeElements"))
        scheme = te.find(qn("a:fontScheme")) if te is not None else None
        major = scheme.find(qn("a:majorFont")) if scheme is not None else None
        minor = scheme.find(qn("a:minorFont")) if scheme is not None else None
        def _font(f):
            if f is None:
                return None
            latin = f.find(qn("a:latin"))
            ea = f.find(qn("a:ea"))
            return {
                "latin": latin.get("typeface") if latin is not None else None,
                "ea": ea.get("typeface") if ea is not None else None,
            }
        if major is not None or minor is not None:
            fonts = {"major": _font(major), "minor": _font(minor)}
    slides = []
    for i, sp in enumerate(pkg.slide_part_names(), 1):
        lpart = pkg.layout_part_for_slide(sp)
        texts = []
        sroot = pkg.read_xml(sp)
        for t in sroot.iter(qn("a:t")):
            if t.text:
                texts.append(t.text)
        slides.append({
            "index": i,
            "part": sp,
            "layout": os.path.basename(lpart) if lpart else None,
            "layout_part": lpart,
            "text_head": ("".join(texts))[:120],
        })
    return {
        "package": path,
        "slide_size_emu": pkg.slide_size(),
        "theme_fonts": fonts,
        "layouts": pkg.list_layouts(),
        "slides": slides,
        "has_notesMaster": pkg.has("ppt/notesMasters/notesMaster1.xml"),
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "inspect":
        info = inspect_package(sys.argv[2])
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        sys.stderr.write("usage: pptx_kit.py inspect <file.pptx>\n")
        sys.exit(2)
