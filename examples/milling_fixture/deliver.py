"""Run in a Host SolidWorks Python scope containing HERE, sw, swconst and Model."""
import json
from pathlib import Path
import traceback
from time import perf_counter
from System import Array, Double, String

folder = HERE / 'fixture'
layout = json.loads((folder/'layout.json').read_text('utf8'))
parts = layout['parts']
logfile = folder/'host.log'
start = perf_counter()
NOTES = {'2': {'配合': '工作段 Ø35g6；安装段 Ø18r6；同轴度 Ø0.02 A', '热处理': '渗碳深度 0.8–1.2 mm，HRC55–60'},
         '3': {'热处理': 'HRC35–40，发黑'}}


def native_name(number):
    # Other open assemblies already use 10.SLDPRT through 29.SLDPRT in this session.
    return number.zfill(3) if int(number)>=10 else number


def log(*values):
    with logfile.open('a', encoding='utf8') as stream:
        print(round(perf_counter()-start,3), *values, file=stream)


def import_parts(initial=None):
    preference=swconst.swUserPreferenceToggle_e.swMultiCAD_Enable3DInterconnect
    original=sw.GetUserPreferenceToggle(preference)
    try:
        sw.SetUserPreferenceToggle(preference,False)
        sw.DocumentVisible(False,1)
        for number, row in parts.items():
            target=folder/f'{native_name(number)}.SLDPRT'
            source=folder/f'{number}.stp'
            if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
                continue
            log('import', number)
            doc, errors = initial if number=='1' and initial else sw.LoadFile4(str(source),'r',None,0)
            if errors or not doc:
                raise RuntimeError((number,errors))
            model=Model(doc)
            try:
                volume=model.mass['volume']*1e9
                tolerance=.001 if number in ('16','18') else .0001
                if len(model.bodies())!=1 or abs(volume-row['volume'])>max(.05, tolerance*row['volume']):
                    raise ValueError((number,volume,row['volume']))
                model.props['名称']=row['name']
                model.props['材料']=row['material']
                if row['standard']:
                    model.props['标准']=row['standard']
                for key,value in NOTES.get(number,{}).items():
                    model.props[key]=value
                if number in ('1','20','25'):
                    color={'1':[.42,.54,.65], '20':[.88,.68,.33], '25':[.32,.35,.38]}[number]
                    doc.MaterialPropertyValues=Array[Double](color+[.3,.8,.25,.45,0,0])
                model.save(str(target))
                log('saved',number,round(volume,4))
            finally:
                sw.CloseDoc(doc.GetPathName() or doc.GetTitle())
    finally:
        sw.DocumentVisible(True,1)
        sw.SetUserPreferenceToggle(preference,original)


def assembly():
    model=Model.new_assembly(units='mm')
    native=model.doc.as_('IAssemblyDoc')
    expected={}
    paths=[]
    transforms=[]
    rotations={'2':(-1,0,0,0,-1,0,0,0,1), '3':(0,1,0,0,0,1,1,0,0)}
    for number,row in parts.items():
        rotation=rotations.get(number,(1,0,0,0,1,0,0,0,1))
        for index,(position,_) in enumerate(row['poses'],1):
            values=list(rotation)+[length*.001 for length in position]+[1,0,0,0]
            expected[f'{native_name(number)}-{index}']=values
            paths.append(str(folder/f'{native_name(number)}.SLDPRT'))
            transforms.extend(values)
    try:
        log('add',len(paths))
        native.AddComponents3(Array[String](paths),Array[Double](transforms),Array[String](['']*len(paths)))
        components={part.Name2:part for part in native.GetComponents(True)}
        if components.keys()!=expected.keys():
            raise ValueError(sorted(components))
        model.doc.ClearSelection2(True)
        for name,component in components.items():
            if folder / (name.split('-')[0]+'.SLDPRT') != Path(component.GetPathName()):
                raise RuntimeError((name,component.GetPathName()))
            values=expected[name]
            error=max(abs(actual-want) for actual,want in zip(component.Transform2.ArrayData,values))
            if error>1e-7:
                log('adjust',name,error)
                if component.IsFixed():
                    component.Select4(False,None,False)
                    native.UnfixComponent()
                    model.doc.ClearSelection2(True)
                model.transform_component(component,sw.GetMathUtility().CreateTransform(Array[Double](values)))
        for component in components.values():
            if not component.IsFixed():
                component.Select4(True,None,False)
        native.FixComponent()
        model.doc.ClearSelection2(True)
        model.doc.ForceRebuild3(False)
        for name,component in components.items():
            error=max(abs(actual-want) for actual,want in zip(component.Transform2.ArrayData,expected[name]))
            if error>1e-7 or not component.IsFixed():
                raise RuntimeError((name,error,component.IsFixed()))
        log('rebuilt',len(components),model.mass['volume']*1e9)
        model.doc.ShowNamedView2('*Isometric',7)
        model.doc.ViewZoomtofit2()
        model.save(str(folder/'JJ.SLDASM'))
        model.export(str(folder/'JJ.stp'),options={'ap':214})
        log('exported JJ')
    finally:
        model.close(discard=True)


def batch(initial=None):
    log('start')
    try:
        import_parts(initial)
        log('parts ready')
        assembly()
    except Exception:
        log(traceback.format_exc())
        raise
