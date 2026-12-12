"""Build the Word image submission from native model and A1 drawing exports.

Run outside SOLIDWORKS: python report.py. Requires python-docx, Pillow and
Poppler pdftoppm in PATH. Optionally pass the desired Word filename as argv[1].
"""
import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from PIL import Image, ImageFilter

from parts_list import PARTS, SECTION_PARTS

HERE=Path(__file__).resolve().parent

def model_report(here, filename):
    d=Document()
    sec=d.sections[0]
    sec.page_width,sec.page_height=Mm(210),Mm(297)
    sec.left_margin,sec.right_margin=Mm(17),Mm(17)
    sec.top_margin,sec.bottom_margin=Mm(17),Mm(16)
    sec.header_distance,sec.footer_distance=Mm(8),Mm(8)
    normal=d.styles["Normal"]
    for name,size in (("Normal",11),("Title",19),("Heading 1",16),("Heading 2",13)):
        style=d.styles[name]
        style.font.name="Times New Roman"
        style.font.size=Pt(size)
        fonts=style.element.get_or_add_rPr().rFonts
        for attr in ("asciiTheme","hAnsiTheme","eastAsiaTheme","cstheme"):
            fonts.attrib.pop(qn("w:"+attr),None)
        fonts.set(qn("w:eastAsia"),"宋体")
    normal.paragraph_format.space_after=Pt(5)
    normal.paragraph_format.line_spacing=1.1
    sec.header.paragraphs[0].text="第十三届全国大学生先进成图技术与产品信息建模创新大赛　机械类"
    footer=sec.footer.paragraphs[0]
    footer.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run("电感分度头　·　")
    field=OxmlElement("w:fldSimple")
    field.set(qn("w:instr"),"PAGE")
    footer._p.append(field)
    def page(title):
        h=d.add_heading(title,1)
        h.paragraph_format.page_break_before=True
    def figure(p, source, w, h):
        with Image.open(source) as im:
            content = source
            if source.suffix.lower() == ".jpg":
                # The viewport is panoramic. Fit the part and its shadow in the
                # allotted cell without scaling down large areas of empty sky.
                gray = im.convert("L")
                edges = gray.filter(ImageFilter.FIND_EDGES)
                inner = edges.crop((3,3,im.width-3,im.height-3))
                box = inner.point(lambda v: 255 if v > 22 else 0).getbbox()
                if box:
                    x0,y0,x1,y1 = (v+3 for v in box)
                    pad = max(15,int(.09*max(x1-x0,y1-y0)))
                    frame = (max(0,x0-pad),max(0,y0-pad),
                             min(im.width,x1+pad),min(im.height,y1+pad))
                    im = im.crop(frame)
                    content = BytesIO()
                    im.save(content,"JPEG",quality=93)
                    content.seek(0)
            iw,ih=im.size
            scale=min(w/iw,h/ih)
            p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after=Pt(2)
            p.add_run().add_picture(content if isinstance(content,BytesIO) else str(content),
                                    width=Mm(iw*scale),height=Mm(ih*scale))
    def gallery(items,width=84,height=62):
        table=d.add_table(rows=1,cols=len(items))
        table.autofit=False
        for col,(src,title) in zip(table.columns,items):
            col.width=Mm(176/len(items))
            cell=col.cells[0]
            cell.width=col.width
            figure(cell.paragraphs[0],src,width,height)
            caption=cell.add_paragraph(title)
            caption.alignment=WD_ALIGN_PARAGRAPH.CENTER
            caption.runs[0].font.size=Pt(10)
            caption.paragraph_format.space_after=Pt(5)
        return table
    def img(n,kind): return here/"views"/f"{n:02d}-{kind}.jpg"
    def part(n,first=False):
        name,q,material,std=PARTS[n]
        h=d.add_heading(f"{n:02d}　{name}",1 if first else 2)
        h.paragraph_format.page_break_before=first
        d.add_paragraph("　　".join(filter(None,[f"装配数量　{q}",f"材料　{material}" if material else "",std])))
        gallery([(img(n,"iso"),"轴测视图"),(img(n,"reverse"),"反向视图")],height=67)
        if n in SECTION_PARTS:
            gallery([(img(n,"section"),"剖切视图")],width=150,height=96)
    d.add_heading("电感分度头　三维建模与装配",0)
    d.add_paragraph("蜗杆带动蜗轮与主轴转动。与主轴同步转动的齿轮和固定齿圈之间的相对转角，改变两者之间的电感量，用于测量分度角。")
    gallery([(img(0,"iso"),"装配体轴测视图"),(img(0,"reverse"),"装配体反向视图")],height=64)
    gallery([(img(0,"section"),"沿主轴轴线剖切")],width=155,height=99)
    page("装配爆炸图")
    gallery([(img(0,"exploded"),"沿主轴、蜗杆和法兰安装方向分解的组件")],width=170,height=175)
    with TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        raster=tmp/"drawing"
        subprocess.run(["pdftoppm","-png","-singlefile","-scale-to","5200",str(here/"indexing_head.pdf"),str(raster)],check=True)
        full=raster.with_suffix(".png")
        page("装配工程图")
        gallery([(full,"A1 图纸全幅　·　装配剖视、技术要求、明细表及标题栏")],width=172,height=162)
        labels={"section-a":"A—A　主轴剖视图（主视图）：中心高、蜗杆中心距及配合","section-b":"B—B　蜗杆剖视图：壳体与底座配合",
                "top":"俯视图及剖切位置：外形尺寸","bottom":"C 向视图：安装槽","iso":"轴测图"}
        bounds=json.loads((here/"views"/"drawing_views.json").read_text(encoding="utf-8"))
        with Image.open(full) as orig:
            W,H=orig.size
            for tag in labels:
                x0,y0,x1,y1=bounds[tag]
                # Margins (left, right, top, bottom; m) keep the labels, balloons and dimension lines.
                l,r,t,b={"section-a":(.055,.06,.035,.035),"section-b":(.03,.045,.03,.01),
                         "top":(.04,.015,.03,.01),"bottom":(.015,.025,.04,.01),"iso":(0,-.012,.0,.0)}[tag]
                box=(max(0,int((x0-l)/.841*W)),max(0,int((.594-y1-t)/.594*H)),
                     min(W,int((x1+r)/.841*W)),min(H,int((.594-y0+b)/.594*H)))
                out=tmp/(tag+".png")
                orig.crop(box).save(out)
        for pair in (("section-a","section-b"),("top","bottom"),("iso",)):
            page("工程图分视图")
            for tag in pair:
                gallery([(tmp/(tag+".png"),labels[tag])],width=150,height=99)
    # Preserve item order; compact consecutive short entries on one page.
    pending=False
    for n in PARTS:
        if n in SECTION_PARTS:
            part(n,True)
            pending=False
        else:
            part(n,not pending)
            pending=not pending
    d.core_properties.title="电感分度头　三维建模与装配"
    d.core_properties.subject="第十三届全国先进成图大赛　机械类三维建模试题"
    d.save(filename)

if __name__=="__main__":
    model_report(HERE,Path(sys.argv[1]) if len(sys.argv)>1 else HERE/"电感分度头-选手上交文件.docx")

