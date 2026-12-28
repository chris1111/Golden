import sys,os,struct,plistlib,json,subprocess,types,unittest,tempfile,shutil
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parent.parent/'graphics'))
import golden_graphics as g
def thin(sub,cpu=g.X86_64,n=500): return struct.pack('<IIIIIIII',0xFEEDFACF,cpu,sub,6,0,0,0,0)+b'\x90'*n
def fat(subs):
    out=struct.pack('>II',0xCAFEBABE,len(subs)); body=b''; off=4096
    for c,s in subs:
        out+=struct.pack('>IIIII',c,s,off,532,12); body+=thin(s,c).ljust(4096,b'\0'); off+=4096
    return out.ljust(4096,b'\0')+body
class FakeCut:
    def __init__(s,fail=None): s.fail=fail
    def paths(s,c,prefix):
        return [p for p in ['/System/Library/Extensions/AppleIntelKBLGraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelKBLGraphicsMTLDriver'] if p.startswith(prefix)] if s.fail!='absent' else []
    def cut(s,c,p,out):
        if s.fail=='cut': raise g.Stop('no')
        out.write_bytes(thin(8)); return {'stats':{}}
class T(unittest.TestCase):
    def setUp(s):
        s.t=Path(tempfile.mkdtemp()); r=s.r=s.t/'root'; e=r/g.EXTENSIONS
        (r/'System/Library/CoreServices').mkdir(parents=True); s.ver('26.7.5')
        d=r/g.CACHES[0]; d.mkdir(parents=True); (d/'dyld_shared_cache_x86_64h').write_bytes(b'x')
        for b,exe,files in [(g.METAL,'AppleIntelKBLGraphicsMTLDriver',{'libigdmd.dylib':thin(8)}),('AppleIntelGraphicsShared.bundle','libigc.dylib',{'libigc.dylib':thin(8),'libMTLIGCCompilerPlugin.dylib':fat([(g.X86_64,8)]),'ok.dylib':fat([(g.X86_64,3),(0x100000C,2)]),'data.bin':b'hello world 123'})]:
            m=e/b/'Contents/MacOS'; m.mkdir(parents=True)
            (m.parent/'Info.plist').write_bytes(plistlib.dumps({'CFBundleExecutable':exe,'NSPrincipalClass':'X'}))
            for n,c in files.items(): (m/n).write_bytes(c); os.chmod(m/n,0o555)
        for k in g.KEXTS:
            (e/k/'Contents').mkdir(parents=True); (e/k/'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleVersion':'26.0.1'}))
        s.calls=[]
        def run(*a):
            a=[str(x) for x in a]; s.calls.append(a)
            if a[0]=='/bin/cp': shutil.copytree(a[-2],a[-1],symlinks=True)
            elif a[0].endswith('chmod'): subprocess.check_call(['chmod']+a[1:])
            elif 'clang' in a: Path(a[a.index('-o')+1]).write_text('#!/bin/sh\ncase "$1" in *%s*) echo boom >&2; exit 1;; esac\n'%s.bad); os.chmod(a[a.index('-o')+1],0o755)
            elif a[0].endswith('codesign') and '-f' in a:
                assert '.bundle' not in a[-1]; open(a[-1],'ab').write(b'SIGNED')
            return ''
        g.run=run; s.bad='NOTHING'; g.platform=types.SimpleNamespace(machine=lambda:'x86_64'); g.say=lambda *a:None
    def ver(s,v): (s.r/'System/Library/CoreServices/SystemVersion.plist').write_bytes(plistlib.dumps({'ProductVersion':v,'ProductBuildVersion':'25G450'}))
    def snap(s): return {str(p):p.read_bytes() for p in s.r.rglob('*') if p.is_file()}
    def go(s,c=None): o=s.t/'out'; o.mkdir(); before=s.snap(); f=g.prepare(s.r,o,c or FakeCut()); s.assertEqual(before,s.snap()); return o,f
    def test_ok(s):
        o,f=s.go(); s.assertEqual(f,[]); m=json.loads((o/'golden-graphics.json').read_text())
        s.assertEqual(len(m['files']),5); s.assertEqual(m['kexts'][g.KEXTS[0]],'26.0.1')
        for x in m['files']:
            s.assertTrue(any(c==g.X86_64 and b==3 for _,c,b,_ in g.slices(o/x['path'])),x)
        d=[x for x in m['files'] if x['path'].endswith('MTLDriver')][0]; s.assertEqual(d['source'],'cache')
        s.assertFalse([x for x in m['files'] if x['path'].endswith('ok.dylib')][0]['relabelled'])
        signed=[c[-1] for c in s.calls if '-f' in c]; s.assertEqual(len(signed),4); s.assertFalse(any('ok.dylib' in c for c in signed))
        p=(o/m['files'][0]['path']); s.assertFalse((o/'loader').exists()); s.assertFalse((o/'signing').exists()); s.assertEqual(sum((o/x['path']).read_bytes().endswith(b'SIGNED') for x in m['files']),4)
    def test_only_label_bytes_change(s):
        for data in (thin(8),fat([(g.X86_64,8)])):
            p=s.t/'f'; p.write_bytes(data); s.assertTrue(g.relabel(p)); n=p.read_bytes(); s.assertEqual(len(n),len(data)); s.assertEqual({(a,b) for a,b in zip(data,n) if a!=b},{(8,3)}); s.assertFalse(g.relabel(p))
    def test_load_failure(s): s.bad='out*libigc.dylib'; o,f=s.go(); s.assertEqual(len(f),1); s.assertIn('boom',f[0])
    def test_same_as_apple(s):
        s.bad='libMTLIGC'; o,f=s.go(); s.assertEqual(f,[]); m=json.loads((o/'golden-graphics.json').read_text()); x=[x for x in m['files'] if 'libMTLIGC' in x['path']][0]; s.assertTrue(x['as_apple']); s.assertFalse(x['loads'])
    def test_missing(s):
        with s.assertRaisesRegex(g.Stop,'neither'): s.go(FakeCut('absent'))
    def test_cutfail(s):
        with s.assertRaises(g.Stop): s.go(FakeCut('cut'))
    def test_golden_refused(s):
        s.ver('27.2.1')
        with s.assertRaisesRegex(g.Stop,'Tahoe'): s.go()

if __name__=='__main__': unittest.main()
