"""Run in a Host SolidWorks Python scope containing HERE, sw, swconst and Model."""
import json
from pathlib import Path
import traceback
from time import perf_counter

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


COLORS = {'1': (.42, .54, .65), '20': (.88, .68, .33), '25': (.32, .35, .38)}
ROTATIONS = {'2': (-1, 0, 0, 0, -1, 0, 0, 0, 1), '3': (0, 1, 0, 0, 0, 1, 1, 0, 0)}


def import_parts(initial=None):
    sw.DocumentVisible(False, 1)        # import without opening windows
    try:
        for number, row in parts.items():
            target=folder/f'{native_name(number)}.SLDPRT'
            source=folder/f'{number}.stp'
            if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
                continue
            log('import', number)
            model=Model(initial[0]) if number=='1' and initial else Model.import_file(source)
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
                if number in COLORS:
                    model.set_color(COLORS[number])
                model.save(str(target))
                log('saved',number,round(volume,4))
            finally:
                model.close(discard=True)
    finally:
        sw.DocumentVisible(True, 1)


def assembly():
    model=Model.new_assembly(units='mm')
    items=[(folder/f'{native_name(number)}.SLDPRT', [length*.001 for length in position], ROTATIONS.get(number))
           for number,row in parts.items() for position,_ in row['poses']]
    try:
        log('add',len(items))
        components=model.add_components([item if item[2] else item[:2] for item in items], fixed=True)
        model.rebuild(force=True)
        if any(not component.IsFixed() for component in components):
            raise RuntimeError('not all components fixed')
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
