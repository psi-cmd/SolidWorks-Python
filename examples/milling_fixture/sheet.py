"""Use the same Host namespace as deliver.py to reproduce the A1 sheet."""
from swpy import drawing as D
from math import sqrt
from System import Array, Double


def draw_views():
    global asm, drw, plan, main, wedge, linkage, iso, start
    start=perf_counter()
    path=str(folder/'JJ.SLDASM')
    asm=Model.open(path).activate()
    if 'JJ-ISO' not in asm.doc.GetModelViewNames():
        side,front,up=1/sqrt(2),1/sqrt(6),1/sqrt(3)
        pose=[side,-front,up,side,front,-up,0,2*front,up,0,0,0,1,0,0,0]
        asm.doc.ActiveView.Orientation3=sw.GetMathUtility().CreateTransform(Array[Double](pose))
        asm.doc.ViewZoomtofit2()
        asm.doc.NameView('JJ-ISO')
        asm.save()
    drw=asm.create_drawing('gb',views=None,units='mm')
    old=D.sheets(drw)[0]
    drw.add_sheet('装配图',(.841,.594),scale=(1,1),first_angle=True)
    drw.delete_sheet(old)
    drw.frame()
    plan=drw.add_view(path,'*Front',(.186,.155),scale=(1,1))
    log('plan',list(plan.GetOutline()))
    main=drw.section_view(plan,((-.149,.0275,0),(.149,.0275,0)),(.186,.28),'A',flip=True,exclude=['2'])
    log('main',list(main.GetOutline()),D.to_sheet(main,(0,0,.120)),D.to_sheet(main,(0,0,0)))
    # A cut 4.5 mm off the screw axis also shows the retaining ring in its groove.
    wedge=drw.section_view(plan,((-.149,-.033,0),(.149,-.033,0)),(.186,.31),'B',flip=True,
                           exclude=['026','7','022','021','024'])
    wedge.RemoveAlignment()
    wedge.Position=Array[Double]([.486,.28])
    log('wedge',list(wedge.GetOutline()))
    linkage=drw.section_view(wedge,((-.149,0,.05),(.149,0,.05)),(.486,.155),'C',exclude=['015','019','027'])
    log('linkage',list(linkage.GetOutline()))
    iso=drw.add_view(path,'JJ-ISO',(.735,.45),scale=(1,2))
    log('iso',list(iso.GetOutline()))


def horizontal(view,component):
    result=[]
    for edge in D.view_edges(view,component):
        curve=edge.GetCurve()
        if curve.IsLine():
            owner=D.entity_component(edge)
            first,last=[D.to_sheet(view,curve.Evaluate2(t,0)[:3],owner) for t in curve.GetEndParams()[1:3]]
            if abs(first[1]-last[1])<1e-7 and abs(first[0]-last[0])>.0001:
                left,right=sorted((first[0],last[0]))
                result.append((round(first[1],7),left,right,edge))
    return result


def dimensions():
    sizes={}
    def dimension(view,one,two,kind,at,label):
        display=drw.dimension(view,one,two,kind=kind,at=at)
        display.ShowParenthesis=False
        sizes[label]=round(D.dimension_value(display)*1000,3)
        log(label,sizes[label])
        return display

    def axis(view,first,last):
        return drw.axis_line(view,D.to_sheet(view,first),D.to_sheet(view,last))

    pin=axis(main,(-.073,.0275,.12),(.066,.0275,.12))
    axis(wedge,(-.112,-.0375,.078),(.072,-.0375,.078))
    axis(wedge,(.022,-.0375,.066),(.022,-.0375,.132))
    axis(wedge,(.029,-.0275,.1),(.126,-.0275,.1))
    axis(linkage,(0,-.041,.05),(0,.064,.05))
    axis(linkage,(.016,-.0275,.05),(.093,-.0275,.05))
    base_edges=horizontal(main,'1-1')
    arm_edges=horizontal(main,'020-1')
    bottom=min(base_edges,key=lambda row:row[0])[3]
    upper=max(arm_edges,key=lambda row:row[0])[3]
    dimension(main,bottom,pin,'vertical',(.047,.408),'pin_height')
    dimension(main,bottom,upper,'vertical',(.035,.43),'height')
    for edges,size,at,fit in [(arm_edges,.035,(.306,.475),('H8','g6')),(base_edges,.018,(.072,.474),('H7','r6'))]:
        centre=D.to_sheet(main,(0,0,.12))[1]
        ends=[max((row for row in edges if abs(row[0]-level)<1e-6),key=lambda row:row[2]-row[1])[3]
              for level in (centre-size/2,centre+size/2)]
        display=dimension(main,*ends,'vertical',at,'diameter_'+fit[1])
        display.SetText(D._c.swDimensionTextParts_e.swDimensionTextPrefix,'<MOD-DIAM>')
        D.tolerance(display,'fit',hole_fit=fit[0],shaft_fit=fit[1])

    straight=horizontal(plan,'1-1')
    low=min(straight,key=lambda row:row[0])[3]
    high=max(straight,key=lambda row:row[0])[3]
    dimension(plan,low,high,'vertical',(.037,.162),'base_width')
    slots=[edge for edge in D.view_edges(plan,'1-1') if edge.GetCurve().IsCircle()
           and abs(edge.GetCurve().CircleParams[6]-.007)<1e-6]
    slots.sort(key=lambda edge:edge.GetCurve().CircleParams[0])
    dimension(plan,slots[0],slots[-1],'horizontal',(.183,.248),'slot_spacing')
    slot=drw.dimension(plan,slots[0],kind='radius',at=(.082,.179))
    slot.SetText(D._c.swDimensionTextParts_e.swDimensionTextPrefix,'2×R')
    slot.ShowParenthesis=False
    sizes['slot_radius']=round(D.dimension_value(slot)*1000,3)
    return sizes


def callouts():
    seen=set()
    def pick(name):
        number=int(name.split('/')[-1].split('-')[0])
        if number not in seen and number in targets:
            seen.add(number)
            return str(number)

    for view,targets in [(main,{1,2,20}),(linkage,{13,14,15,16,17,18,19,27}),
                         (wedge,{5,6,7,8,9,10,11,12,25,26}),(plan,set(range(1,30)))]:
        gap=.019 if view in (plan,wedge) else .009
        drw.balloons(view,layout='sides',style='underline',numbers=pick,gap=gap,pitch=.008)
        log(view.Name,sorted(seen))
    return sorted(seen)


def legend():
    rows=[[number,row['name'],str(len(row['poses'])),row['material'],row['standard']]
          for number,row in reversed(list(parts.items()))]
    rows.append(['序号','名称','数量','材料','标准'])
    drw.table(rows,(.646,.267),widths=[.014,.067,.014,.027,.063],row_height=.007,text_height=.0035,border='thick')
    drw.table([['支架铣削夹具','装配图'],['第十五届全国成图大赛','机械类  A 卷'],['图号  JJ-00','比例  1∶1']],
              (.646,.057),widths=[.115,.070],row_height=.0155,text_height=.0045,border='thick')
    drw.note('轴测图   1∶2',(.713,.365))
    drw.requirements(['支架 20 的主孔套入定位销 2，A 面贴紧支承板 14。',
                      '拧紧螺母 21，使压板 3 上端压紧支架，长支杆 15 顶紧侧面。',
                      '转动把手 25，使辅助支承 7 轻触悬臂下表面。',
                      '松开螺母后，压板应能上提取出，两支杆应复位。'],(.656,.339))


def publish(sizes,balloons):
    drw.doc.ForceRebuild3(False)
    views={view.Name:dict(scale=view.ScaleDecimal,bounds_m=list(view.GetOutline()),hatches=view.GetFaceHatchCount())
           for view in [plan,main,wedge,linkage,iso]}
    drw.save(str(folder/'ZPTZ.SLDDRW'))
    drw.export(str(folder/'ZPTZ.pdf'))
    drw.export(str(folder/'ZPTZ.dwg'))
    result=dict(views=views,dimensions_mm=sizes,item_numbers=balloons)
    (folder/'sheet.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
    log('exported ZPTZ')


def drawing():
    draw_views()
    sizes=dimensions()
    balloons=callouts()
    legend()
    publish(sizes,balloons)
    drw.close(discard=True)
    asm.close(discard=True)
