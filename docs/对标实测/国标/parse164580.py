import re,html,sys
NUM=re.compile(r'[\d.]+|/|-|—|')
def parse(path):
    t=open(path,encoding='utf-8',errors='ignore').read()
    t=re.sub(r'<script.*?</script>|<style.*?</style>','',t,flags=re.S)
    out=[];cur=None
    for r in re.findall(r'<tr.*?</tr>',t,flags=re.S):
        cells=[re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>','',c))).strip() for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>',r,flags=re.S)]
        if not cells: continue
        if cells[0].startswith(('螺紋尺寸','螺纹规格','螺紋規格','螺纹尺寸')) or cells[0].startswith('螺纹尺寸') or cells[0].startswith('規格') or cells[0].startswith('公稱尺寸') or cells[0].startswith('公称'):
            cur={'head':cells[0],'sizes':cells[1:],'labels':[],'rows':[]};out.append(cur);continue
        if cur is None: continue
        if len(cells)==len(cur['sizes']) and all(NUM.fullmatch(c) for c in cells):
            cur['rows'].append(cells)
        elif len(cur['rows'])==0:
            cur['labels'].append(cells)
    return out
if __name__=='__main__':
    for tb in parse(sys.argv[1]):
        print(tb['head'],tb['sizes'])
        print('  labels:',[' '.join(l) for l in tb['labels']])
        for r in tb['rows']: print('  ',r)
